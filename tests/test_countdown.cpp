#include "../src/countdown.h"

#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static bool minutesAndSecondsAreShownUnderAnHour()
{
    return check(Countdown(QDateTime::fromSecsSinceEpoch(1795039880, Qt::UTC),
                           QDateTime::fromSecsSinceEpoch(1795040115, Qt::UTC)).text()
                     == QLatin1String("03:55"),
                 "Countdown of 235 s was not 03:55");
}

static bool hoursAreShownInFrontOnceThereAreAny()
{
    return check(Countdown(QDateTime::fromSecsSinceEpoch(1700000000, Qt::UTC),
                           QDateTime::fromSecsSinceEpoch(1700004237, Qt::UTC)).text()
                     == QLatin1String("1:10:37"),
                 "Countdown of 4237 s was not 1:10:37");
}

static bool aMomentAlreadyPassedCountsAsZero()
{
    return check(Countdown(QDateTime::fromSecsSinceEpoch(1795040300, Qt::UTC),
                           QDateTime::fromSecsSinceEpoch(1795040115, Qt::UTC)).text()
                     == QLatin1String("00:00"),
                 "Countdown to a past moment was not 00:00");
}

int main()
{
    const bool results[] = {
        minutesAndSecondsAreShownUnderAnHour(),
        hoursAreShownInFrontOnceThereAreAny(),
        aMomentAlreadyPassedCountsAsZero(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_countdown: all passed\n");
    return 0;
}
