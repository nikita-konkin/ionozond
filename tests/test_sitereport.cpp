#include "../src/sitereport.h"

#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static QByteArray json()
{
    return QByteArray(
        "{\"stations\":["
        "{\"station\":\"yoshkar-ola-2\",\"last_report\":\"2026-11-24T07:10:08Z\",\"age_s\":655277.7,\"healthy\":false},"
        "{\"station\":\"zbook-7\",\"last_report\":\"2026-12-02T09:53:41Z\",\"age_s\":379.0,\"healthy\":true}"
        "]}");
}

static QDateTime now()
{
    return QDateTime(QDate(2026, 12, 2), QTime(10, 0, 0), Qt::UTC);
}

static bool aFreshHealthyReportIsShownInMinutes()
{
    return check(SiteReport(json(), QLatin1String("zbook-7"), now()).text()
                     == QString::fromUtf8("отчёт 6 мин назад · ✓"),
                 "Fresh healthy report was not shown in minutes");
}

static bool aWeekOldReportIsShownInDays()
{
    return check(SiteReport(json(), QLatin1String("yoshkar-ola-2"), now()).text()
                     == QString::fromUtf8("отчёт 8 дн. назад · ✗"),
                 "Week old report was not shown in days");
}

static bool aReportOlderThanTenMinutesIsRed()
{
    return check(SiteReport(json(), QLatin1String("yoshkar-ola-2"), now()).level() == 2,
                 "Report older than ten minutes was not red");
}

static bool aFreshHealthyReportIsNotTinted()
{
    return check(SiteReport(json(), QLatin1String("zbook-7"), now()).level() == 0,
                 "Fresh healthy report was tinted");
}

static bool theAgeComesFromTheLastReport()
{
    return check(SiteReport(json(), QLatin1String("zbook-7"), now()).age() == 379,
                 "Age did not come from the last report");
}

static bool anUnlistedStationHasNoAge()
{
    return check(SiteReport(json(), QLatin1String("sodankyla"), now()).age() < 0,
                 "Unlisted station had an age");
}

static bool anUnlistedStationSaysSo()
{
    return check(SiteReport(json(), QLatin1String("sodankyla"), now()).text()
                     == QString::fromUtf8("станции нет на сайте"),
                 "Unlisted station did not say so");
}

static bool anAnswerThatIsNotJsonSaysSo()
{
    return check(SiteReport(QByteArray("<html>500</html>"), QLatin1String("zbook-7"), now()).text()
                     == QString::fromUtf8("ответ сайта не разобран"),
                 "Answer that is not JSON did not say so");
}

int main()
{
    const bool results[] = {
        aFreshHealthyReportIsShownInMinutes(),
        aWeekOldReportIsShownInDays(),
        aReportOlderThanTenMinutesIsRed(),
        aFreshHealthyReportIsNotTinted(),
        theAgeComesFromTheLastReport(),
        anUnlistedStationHasNoAge(),
        anUnlistedStationSaysSo(),
        anAnswerThatIsNotJsonSaysSo(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_sitereport: all passed\n");
    return 0;
}
