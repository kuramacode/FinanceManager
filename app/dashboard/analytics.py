"""SQL aggregation, Decimal conversion and bounded chart payloads.

Income/expense magnitudes follow Ledger's AccountBalanceService convention.
Transfers affect the recorded source account but never income or expense totals.
There is no destination account, refund flag, or recurrence flag in this schema.
"""
from collections import defaultdict, OrderedDict
from copy import deepcopy
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import sqrt
from threading import RLock
from time import monotonic
import json

from flask import current_app
from sqlalchemy import func, case, literal
from app.models import db, Accounts, Categories, Transactions, Budget, BudgetCategory
from app.services.exchange_rates import load_latest_rates_from_db
from app.services.preferences_service import local_now
from app.services.budget_services.budget_period_service import get_current_period
from .configuration import DashboardError, date_ranges

ZERO = Decimal('0')


def money(value):
    return float(Decimal(value).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))


class Conversion:
    def __init__(self, currency):
        rates, self.as_of = load_latest_rates_from_db()
        self.rates = {k: Decimal(str(v)) for k, v in rates.items() if Decimal(str(v)).is_finite() and v > 0}
        self.rates['UAH'] = Decimal('1')
        self.currency = currency

    def factor(self, code):
        if code == self.currency:
            return Decimal('1')
        if code not in self.rates or self.currency not in self.rates:
            raise DashboardError(f'Exchange rate unavailable: {code} → {self.currency}. Update exchange rates to calculate this view.', 422)
        return self.rates[code] / self.rates[self.currency]

    def __call__(self, amount, code):
        if not amount:
            return ZERO
        return Decimal(str(amount or 0)) * self.factor(code)


def filtered_query(user_id, filters, *, scope_only=False):
    query = Transactions.query.filter(Transactions.user_id == user_id)
    if filters['accounts']:
        query = query.filter(Transactions.account_id.in_(filters['accounts']))
    if not scope_only:
        if filters['categories']:
            query = query.filter(Transactions.category_id.in_(filters['categories']))
        if filters['types']:
            query = query.filter(Transactions.type.in_(filters['types']))
    return query


def in_period(query, start, end):
    return query.filter(Transactions.date >= datetime.combine(start, time.min),
                        Transactions.date < datetime.combine(end + timedelta(days=1), time.min))


def group_daily(query):
    day = func.date(Transactions.date)
    fields = (day, Transactions.type, Transactions.category_id, Transactions.account_id, Transactions.currency_code)
    return query.with_entities(*fields, func.sum(func.abs(Transactions.amount)),
                               func.count(Transactions.id)).group_by(*fields).all()


def day_range(start, end):
    for offset in range((end - start).days + 1):
        yield start + timedelta(days=offset)


def cache_state():
    return current_app.extensions.setdefault('dashboard_cache', {'entries': OrderedDict(), 'lock': RLock()})


def invalidate_cache():
    state = cache_state()
    with state['lock']:
        state['entries'].clear()


def analytics_dataset(user_id, filters):
    state = cache_state()
    key = (user_id, json.dumps(filters, sort_keys=True), local_now().date().isoformat())
    with state['lock']:
        cached = state['entries'].get(key)
        if cached and monotonic() - cached[0] < 15:
            state['entries'].move_to_end(key)
            return deepcopy(cached[1])
    result = build_dataset(user_id, filters)
    with state['lock']:
        state['entries'][key] = (monotonic(), deepcopy(result))
        while len(state['entries']) > 64:
            state['entries'].popitem(last=False)
    return result


def build_dataset(user_id, filters):
    query = filtered_query(user_id, filters)
    first = query.with_entities(func.min(Transactions.date)).scalar()
    start, end, previous_start, previous_end = date_ranges(filters, first.date() if first else None)
    conv = Conversion(filters['currency'])
    categories = {r.id: r.name for r in Categories.query.filter_by(user_id=user_id)}
    account_query = Accounts.query.filter_by(user_id=user_id)
    if filters['accounts']:
        account_query = account_query.filter(Accounts.id.in_(filters['accounts']))
    accounts = {r.id: r for r in account_query}
    # Aggregate in SQL; raw transaction records are only fetched for the bounded explorer.
    rows = group_daily(in_period(query, min(start, previous_start), max(end, previous_end)))
    current = [r for r in rows if start.isoformat() <= r[0] <= end.isoformat()]
    previous = [r for r in rows if previous_start.isoformat() <= r[0] <= previous_end.isoformat()]
    totals = defaultdict(lambda: ZERO)
    previous_totals = defaultdict(lambda: ZERO)
    counts = 0
    daily = {d.isoformat(): dict(date=d.isoformat(), income=ZERO, expense=ZERO, transfer=ZERO, count=0, categories={}) for d in day_range(start, end)}
    category_amounts, previous_categories = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
    income_sources, currency_amounts, hierarchy = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO), defaultdict(lambda: defaultdict(lambda: ZERO))
    for day, kind, cat, account, code, amount, count in current:
        value = conv(amount, code)
        totals[kind] += value
        counts += count
        daily[day][kind] = daily[day].get(kind, ZERO) + value
        daily[day]['count'] += count
        currency_amounts[code] += value
        if kind == 'expense':
            category_amounts[cat] += value
            hierarchy[cat][account] += value
            daily[day]['categories'][str(cat)] = daily[day]['categories'].get(str(cat), ZERO) + value
        if kind == 'income':
            income_sources[cat] += value
    for _, kind, cat, _, code, amount, _ in previous:
        value = conv(amount, code)
        previous_totals[kind] += value
        if kind == 'expense':
            previous_categories[cat] += value

    # Account balances are stock measures: category/type filters do not change ownership
    # of capital. The client labels this scope alongside all balance visualizations.
    scope = filtered_query(user_id, filters, scope_only=True).filter(Transactions.account_id.in_(list(accounts)))
    first_account_movement = scope.with_entities(func.min(Transactions.date)).scalar()
    opening = {ident: conv(row.balance, row.currency_code) for ident, row in accounts.items()}
    old_rows = scope.filter(Transactions.date < datetime.combine(start, time.min)).with_entities(
        Transactions.account_id, Transactions.type, Transactions.currency_code,
        func.sum(func.abs(Transactions.amount))).group_by(Transactions.account_id, Transactions.type, Transactions.currency_code).all()
    for ident, kind, code, amount in old_rows:
        if kind in ('income', 'expense', 'transfer'):
            opening[ident] += conv(amount, code) * (1 if kind == 'income' else -1)
    movements = defaultdict(lambda: defaultdict(lambda: ZERO))
    account_totals = defaultdict(lambda: ZERO)
    for day, kind, _, ident, code, amount, _ in group_daily(in_period(scope, start, end)):
        if kind not in ('income', 'expense', 'transfer'):
            continue
        value = conv(amount, code)
        movements[day][ident] += value * (1 if kind == 'income' else -1)
        account_totals[kind] += value
    balances = dict(opening)
    net_movements = []
    for day, entry in daily.items():
        before = sum(balances.values(), ZERO)
        for ident, delta in movements[day].items():
            balances[ident] += delta
        entry['balance'] = sum(balances.values(), ZERO)
        entry['accounts'] = {str(k): money(v) for k, v in balances.items()}
        entry['net'] = entry['income'] - entry['expense']
        net_movements.append(entry['balance'] - before)

    category_list = [dict(id=cat, name=categories.get(cat, 'Unknown category'), value=money(category_amounts[cat]),
        previous=money(previous_categories[cat]), children=[dict(name=accounts[a].name if a in accounts else 'Unassigned', value=money(v))
            for a, v in hierarchy[cat].items()]) for cat in set(category_amounts) | set(previous_categories)]
    category_list.sort(key=lambda r: (-r['value'], r['id']))
    period_query = in_period(query, start, end)
    points = []
    for row in period_query.order_by(Transactions.date.desc(), Transactions.id.desc()).limit(1200):
        points.append(dict(id=row.id, date=row.date.isoformat(), amount=money(conv(abs(row.amount), row.currency_code)),
            original_amount=money(row.amount), currency=row.currency_code, type=row.type, category_id=row.category_id,
            category=categories.get(row.category_id, 'Unknown category'), account_id=row.account_id,
            account=accounts[row.account_id].name if row.account_id in accounts else '', description=row.description or ''))

    # Histogram and recurrence use the full query, never the scatter sample.
    codes = [r[0] for r in period_query.with_entities(Transactions.currency_code).distinct()]
    factors = case({code: float(conv.factor(code)) for code in codes}, value=Transactions.currency_code, else_=1) if codes else literal(1)
    amount_expr = func.abs(Transactions.amount) * factors
    maximum = float(period_query.with_entities(func.max(amount_expr)).scalar() or 0)
    width = max(maximum / 10, 0.01)
    bucket = case(*[(amount_expr < width * (i+1), i) for i in range(9)], else_=9)
    bins = dict(period_query.with_entities(bucket, func.count()).group_by(bucket).all())
    histogram = [dict(low=round(i*width, 2), high=round((i+1)*width, 2), count=bins.get(i, 0)) for i in range(10)]
    repeated = ZERO
    description = func.lower(func.trim(Transactions.description))
    recurring_groups = period_query.filter(Transactions.type == 'expense', Transactions.description.isnot(None), description != '').with_entities(
        description, Transactions.category_id, Transactions.account_id, Transactions.currency_code,
        func.count(func.distinct(func.substr(func.cast(Transactions.date, db.String), 1, 7))),
        func.sum(func.abs(Transactions.amount))).group_by(description, Transactions.category_id, Transactions.account_id, Transactions.currency_code)
    for _, _, _, code, months, amount in recurring_groups:
        if months >= 2:
            repeated += conv(amount, code)

    budget_data = build_budgets(user_id, filters, conv)
    closing, initial = sum(balances.values(), ZERO), sum(opening.values(), ZERO)
    mean = sum(net_movements, ZERO) / len(net_movements)
    deviation = sqrt(sum(float(n - mean)**2 for n in net_movements) / max(1, len(net_movements)-1))
    forecast = []
    # No projection without 14 observed calendar days and some actual movements.
    history_days = (end - max(start, first_account_movement.date())).days + 1 if first_account_movement else 0
    if history_days >= 14 and any(net_movements):
        observed = net_movements[-history_days:]
        mean = sum(observed, ZERO) / len(observed)
        deviation = sqrt(sum(float(n - mean)**2 for n in observed) / max(1, len(observed)-1))
        for n in range(31):
            central = float(closing + mean * n)
            spread = 1.96 * deviation * sqrt(n)
            forecast.append(dict(date=(end + timedelta(days=n)).isoformat(), value=round(central, 2),
                                 low=round(central-spread, 2), high=round(central+spread, 2)))
    def normalized(entry):
        return {key: ({k: money(v) for k, v in val.items()} if key == 'categories' else money(val) if isinstance(val, Decimal) else val)
                for key, val in entry.items()}
    summary = dict(income=money(totals['income']), expense=money(totals['expense']), transfers=money(totals['transfer']),
        net=money(totals['income']-totals['expense']), opening=money(initial), closing=money(closing), count=counts,
        average=money((totals['income']+totals['expense']+totals['transfer']) / counts) if counts else 0,
        savings_rate=round(float((totals['income']-totals['expense']) / totals['income'] * 100), 1) if totals['income'] else None,
        previous={kind: money(previous_totals[kind]) for kind in ('income', 'expense', 'transfer')},
        account_income=money(account_totals['income']), account_expense=money(account_totals['expense']), account_transfers=money(account_totals['transfer']))
    return dict(filters=filters, start=start.isoformat(), end=end.isoformat(), previous_start=previous_start.isoformat(),
        previous_end=previous_end.isoformat(), currency=conv.currency, rates_as_of=str(conv.as_of) if conv.as_of else None,
        summary=summary, daily=[normalized(d) for d in daily.values()], categories=category_list,
        accounts=[dict(id=k, name=v.name, opening=money(opening[k]), balance=money(balances[k]), currency=v.currency_code) for k, v in accounts.items()],
        sources=[dict(id=k, name=categories.get(k, 'Unknown category'), value=money(v)) for k, v in income_sources.items()],
        currencies=[dict(name=k, value=money(v)) for k, v in sorted(currency_amounts.items())],
        points=points, sampled=counts > len(points), histogram=histogram,
        recurring=[dict(name='Repeated across months', value=money(repeated)), dict(name='Other expenses', value=money(totals['expense']-repeated))],
        budgets=budget_data, forecast=forecast,
        warnings=dict(negative_legacy=period_query.filter(Transactions.amount < 0).first() is not None,
                      all_truncated=filters['period'] == 'all' and first is not None and first.date() < start))


def build_budgets(user_id, filters, conv):
    budgets = Budget.query.filter_by(user_id=user_id).all()
    links = defaultdict(list)
    for bid, cid in db.session.query(BudgetCategory.budget_id, BudgetCategory.category_id).join(
            Budget, Budget.id == BudgetCategory.budget_id).join(Categories, Categories.id == BudgetCategory.category_id).filter(
                Budget.user_id == user_id, Categories.user_id == user_id):
        links[bid].append(cid)
    result = []
    today = local_now().date()
    for budget in budgets:
        category_ids = links[budget.id]
        if filters['categories'] and not set(category_ids) & set(filters['categories']):
            continue
        period = get_current_period(dict(start_date=budget.start_date, end_date=budget.end_date, period_type=budget.period_type), as_of=today)
        if not period or not all(period):
            continue
        start, end = period
        if today < start or today > end:
            continue
        query = in_period(filtered_query(user_id, filters).filter(Transactions.type == 'expense', Transactions.category_id.in_(category_ids)), start, min(today, end))
        # Budgets retain signed expenses, as in the existing budget service.
        values = query.with_entities(Transactions.currency_code, func.sum(Transactions.amount)).group_by(Transactions.currency_code)
        try:
            spent = sum((conv(amount, code) for code, amount in values), ZERO)
            limit = conv(budget.amount_limit, budget.currency_code)
        except DashboardError as error:
            result.append(dict(id=budget.id, name=budget.name, error=str(error)))
            continue
        elapsed, duration = max(1, (today-start).days+1), (end-start).days+1
        result.append(dict(id=budget.id, name=budget.name, spent=money(spent), limit=money(limit),
            projected=money(spent * Decimal(duration) / elapsed), categories=category_ids,
            start=start.isoformat(), end=end.isoformat(), elapsed=elapsed, duration=duration))
    return result
