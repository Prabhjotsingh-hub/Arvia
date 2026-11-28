from datetime import timedelta

import pandas as pd

from apps.marketdata.models import Company, PriceBar, Watchlist


def companies_for_org(org):
    queryset = Company.objects.filter(is_active=True)
    if org is None:
        return queryset
    ids = Watchlist.objects.filter(organization=org).values_list("company_id", flat=True)
    if ids.exists():
        return queryset.filter(id__in=list(ids))
    return queryset.filter(is_pilot=True)


def price_frame(company, end=None, rows=None):
    queryset = PriceBar.objects.filter(company=company)
    if end is not None:
        queryset = queryset.filter(date__lte=end)
    queryset = queryset.order_by("-date")
    if rows:
        queryset = queryset[:rows]
    data = list(queryset.values("date", "open", "high", "low", "close", "adj_close", "volume"))
    if not data:
        return pd.DataFrame(columns=["open", "high", "low", "close", "adj_close", "volume"])
    frame = pd.DataFrame(data).sort_values("date")
    frame["date"] = pd.to_datetime(frame["date"])
    return frame.set_index("date").astype(float)


def panel(companies, start=None, end=None, fields=("close",)):
    companies = list(companies)
    by_id = {c.pk: c.symbol for c in companies}
    queryset = PriceBar.objects.filter(company_id__in=list(by_id))
    if start is not None:
        queryset = queryset.filter(date__gte=start)
    if end is not None:
        queryset = queryset.filter(date__lte=end)
    data = list(queryset.values("company_id", "date", *fields))
    if not data:
        return {f: pd.DataFrame() for f in fields}
    frame = pd.DataFrame(data)
    frame["symbol"] = frame["company_id"].map(by_id)
    frame["date"] = pd.to_datetime(frame["date"])
    return {f: frame.pivot(index="date", columns="symbol", values=f).sort_index().astype(float) for f in fields}


def close_matrix(companies, end=None, rows=252):
    start = None
    if end is not None:
        start = end - timedelta(days=int(rows * 1.7) + 10)
    return panel(companies, start=start, end=end, fields=("close",))["close"]
