#include "../src/diskforecast.h"

#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static bool todaysRateGivesTheDaysLeft()
{
    return check(DiskForecast(Q_INT64_C(183000000000), Q_INT64_C(5400000000), 43200).days() == 16,
                 "183 GB free at 10.8 GB a day did not give 16 days");
}

static bool nothingWrittenTodayGivesNoEstimate()
{
    return check(DiskForecast(Q_INT64_C(91000000000), 0, 7311).days() < 0,
                 "Forecast without writes today was not refused");
}

static bool aDayNotYetBegunGivesNoEstimate()
{
    return check(DiskForecast(Q_INT64_C(91000000000), Q_INT64_C(4800000), 0).days() < 0,
                 "Forecast at midnight was not refused");
}

int main()
{
    const bool results[] = {
        todaysRateGivesTheDaysLeft(),
        nothingWrittenTodayGivesNoEstimate(),
        aDayNotYetBegunGivesNoEstimate(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_diskforecast: all passed\n");
    return 0;
}
