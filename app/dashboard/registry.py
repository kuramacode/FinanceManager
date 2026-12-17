"""Single source of widget capabilities, presets and configuration defaults."""
from copy import deepcopy
from uuid import uuid4

SCHEMA_VERSION = 1
# type, category, source, compatible chart types, title, analytical purpose
_DEFINITIONS = [
    ('summary', 'Financial Overview', 'summary', ['sparkline'], 'Financial overview', 'Income, expenses, savings and average transaction with period comparison.'),
    ('balance', 'Financial Overview', 'timeline', ['line', 'area'], 'Balance over time', 'Reconstruct account balances from opening amounts and recorded movements.'),
    ('wealth', 'Financial Overview', 'timeline', ['area', 'line'], 'Total capital', 'Follow the value of all selected accounts at constant display exchange rates.'),
    ('accounts', 'Accounts', 'accounts', ['stacked-area', 'bar'], 'Account balances', 'See which accounts contribute to capital over time.'),
    ('assets', 'Accounts', 'accounts', ['bar', 'donut'], 'Asset allocation', 'Compare closing balances, including debt and negative balances.'),
    ('cashflow', 'Cash Flow', 'timeline', ['bar', 'line', 'area'], 'Income & expenses', 'Compare incoming and outgoing money without counting transfers as expenses.'),
    ('cumulative', 'Cash Flow', 'timeline', ['line', 'area'], 'Cumulative cash flow', 'Track cumulative income and spending throughout the selected period.'),
    ('savings', 'Cash Flow', 'timeline', ['area', 'line'], 'Savings trend', 'Measure accumulated income less expenses, excluding transfers.'),
    ('categories', 'Categories', 'categories', ['donut', 'bar', 'treemap'], 'Spending by category', 'Find the categories responsible for spending and inspect their transactions.'),
    ('category_trend', 'Categories', 'timeline', ['stacked-bar', 'line'], 'Category trends', 'Compare category spending across days, weeks, months, quarters or years.'),
    ('treemap', 'Categories', 'categories', ['treemap', 'donut', 'bar'], 'Expense hierarchy', 'Explore expenses grouped by category and account.'),
    ('waterfall', 'Cash Flow', 'summary', ['waterfall'], 'Balance bridge', 'Reconcile opening capital, income, spending and transfer outflows to closing capital.'),
    ('sankey', 'Cash Flow', 'categories', ['sankey'], 'Money flow', 'Compare income sources and spending destinations; funding gaps and retained money are explicit.'),
    ('calendar', 'Calendar', 'daily', ['calendar'], 'Daily activity', 'Locate active spending days and open the underlying transactions.'),
    ('heatmap', 'Calendar', 'daily', ['heatmap'], 'Spending rhythm', 'Find weekday and month patterns in expenses.'),
    ('radar', 'Categories', 'categories', ['radar'], 'Period comparison', 'Compare category expenses against a previous or custom period.'),
    ('scatter', 'Transactions', 'points', ['scatter'], 'Transaction explorer', 'Inspect amounts over time; very large datasets show a labelled recent sample.'),
    ('histogram', 'Transactions', 'histogram', ['histogram'], 'Transaction sizes', 'Understand the full distribution of transaction amounts.'),
    ('transactions', 'Transactions', 'transactions', ['table'], 'Recent transactions', 'Inspect recent records and export all records matching the filters.'),
    ('recurring', 'Transactions', 'recurring', ['donut', 'bar'], 'Repeated & one-off', 'Compare repeated descriptions across months with other expenses; this is an estimate.'),
    ('budgets', 'Budgets', 'budgets', ['bullet'], 'Budget progress', 'Compare spending and projected spend against budget limits in their active periods.'),
    ('forecast', 'Forecasts', 'forecast', ['forecast'], 'Balance outlook', 'Project the next 30 days from daily account movements with an indicative uncertainty band.'),
    ('currencies', 'Financial Overview', 'currencies', ['bar'], 'Currency activity', 'Compare activity by original currency after conversion to one display currency.'),
    ('insights', 'AI Insights', 'summary', ['insights'], 'Financial insights', 'Explain observed changes with transparent rules; open the existing AI assistant for deeper analysis.'),
]
REGISTRY = {kind: dict(type=kind, category=category, source=source, charts=charts,
    title=title, description=description, min_w=3, max_w=12, min_h=3 if kind == 'summary' else 4,
    max_h=10, default_w=12 if kind == 'summary' else 6, default_h=3 if kind == 'summary' else 5)
    for kind, category, source, charts, title, description in _DEFINITIONS}
PRESETS = {
    'overview': ('Overview', ['summary', 'cashflow', 'categories', 'balance', 'budgets', 'transactions', 'insights']),
    'expenses': ('Expenses', ['summary', 'categories', 'category_trend', 'treemap', 'calendar', 'recurring']),
    'income': ('Income', ['summary', 'cashflow', 'cumulative', 'currencies', 'transactions']),
    'budget_planning': ('Budget Planning', ['summary', 'budgets', 'category_trend', 'forecast', 'calendar']),
    'accounts': ('Accounts', ['summary', 'wealth', 'accounts', 'assets', 'waterfall']),
    'advanced': ('Advanced Analytics', ['summary', 'sankey', 'waterfall', 'radar', 'scatter', 'histogram', 'heatmap', 'forecast']),
    'minimal': ('Minimal', ['summary', 'cashflow', 'transactions']),
    'custom': ('Custom', []),
}


def widget(kind):
    definition = REGISTRY[kind]
    return dict(id=uuid4().hex, type=kind, title='', x=0, y=0, w=definition['default_w'],
                h=definition['default_h'], hidden=False, pinned=False,
                config=dict(chart=definition['charts'][0], global_filters=True, filters={},
                            interval=('day' if kind in ('summary', 'balance', 'wealth', 'savings', 'cumulative') else
                                      'week' if kind in ('cashflow', 'accounts', 'category_trend') else 'month'),
                            palette='ledger', legend=True, labels=False,
                            average=False, compare=kind == 'radar', cumulative=kind == 'cumulative',
                            percent=False, compact=False, animation=False, hidden_series=[]))


def preset_widgets(preset):
    result, x, y, row_height = [], 0, 0, 0
    for kind in PRESETS[preset][1]:
        item = widget(kind)
        if x + item['w'] > 12:
            x, y, row_height = 0, y + row_height, 0
        item.update(x=x, y=y)
        x += item['w']
        row_height = max(row_height, item['h'])
        result.append(item)
    return deepcopy(result)
