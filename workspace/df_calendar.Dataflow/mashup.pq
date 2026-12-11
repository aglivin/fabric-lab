section Section1;
shared calendar = let
    StartDate = #date(2024, 1, 1),
    EndDate = #date(2026, 12, 31),
    DateList = List.Dates(StartDate, Duration.Days(EndDate - StartDate) + 1, #duration(1, 0, 0, 0)),
    DateTable = Table.FromList(DateList, Splitter.SplitByNothing(), {"date"}),
    TypedDate = Table.TransformColumnTypes(DateTable, {{"date", type date}}),
    AddedYear = Table.AddColumn(TypedDate, "year", each Date.Year([date]), Int64.Type),
    AddedMonth = Table.AddColumn(AddedYear, "month", each Date.Month([date]), Int64.Type),
    AddedMonthStart = Table.AddColumn(AddedMonth, "month_start", each Date.StartOfMonth([date]), type date),
    AddedQuarter = Table.AddColumn(AddedMonthStart, "quarter", each "Q" & Text.From(Date.QuarterOfYear([date])), type text),
    AddedIsoWeek = Table.AddColumn(AddedQuarter, "iso_week", each Date.WeekOfYear([date], Day.Monday), Int64.Type),
    AddedMonthName = Table.AddColumn(AddedIsoWeek, "month_name", each Date.ToText([date], [Format = "MMM", Culture = "en-US"]), type text),
    AddedIsWeekend = Table.AddColumn(AddedMonthName, "is_weekend", each Date.DayOfWeek([date], Day.Monday) >= 5, type logical)
in
    AddedIsWeekend;
