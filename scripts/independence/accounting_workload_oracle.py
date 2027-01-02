"""Independent exact fixture oracle; no product runtime or database imports."""
from datetime import date

HISTORY = 128
PRECISE_AMOUNT = 9007199254740993
WINDOWS = tuple((date(2027, 1, 1+i % 4), date(2027, 1, 8+i)) for i in range(16))


def model_statement(tenant, lane, starts, ends, *, approved=()):
    """Independent integer oracle; rejected/pending journals are never counted."""
    rows = [(date(2027, 1, 1+index % 31), (lane+1)*100+index) for index in range(HISTORY)]
    approved = tuple(approved)
    if lane not in (0, 1) or len(set(approved)) != len(approved) or any(
            type(index) is not int or not 0 <= index < 24 for index in approved):
        raise ValueError("Invalid checked journal sequence")
    rows += [(date(2027, 2, 28), PRECISE_AMOUNT if index == 0 else (lane+1)*1000+index+1)
             for index in approved]
    closing = sum(amount for day, amount in rows if day <= ends)
    movement = sum(amount for day, amount in rows if starts <= day <= ends)
    return dict(company_id=tenant, currency="LSL", starts=starts.isoformat(), ends=ends.isoformat(),
                income_minor=str(movement), expenses_minor="0", profit_minor=str(movement),
                assets_minor=str(closing), liabilities_minor="0", equity_minor="0",
                unclosed_earnings_minor=str(closing))
