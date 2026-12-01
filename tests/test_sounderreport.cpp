#include "../src/sounderreport.h"

#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static QDateTime moment()
{
    return QDateTime::fromSecsSinceEpoch(1795039880, Qt::UTC);
}

static bool aWaitingLineGivesTheStartOfTheSounding()
{
    SounderReport report;
    report.take(QLatin1String("STATUS NIC2 waiting 1795040115 1795040240"), moment());
    return check(report.start(QLatin1String("NIC2")).toSecsSinceEpoch() == 1795040115,
                 "Waiting line did not give the start of the sounding");
}

static bool aWaitingLineGivesTheStopOfTheSounding()
{
    SounderReport report;
    report.take(QLatin1String("STATUS Ro-7 waiting 1795040115 1795040240"), moment());
    return check(report.stop(QLatin1String("Ro-7")).toSecsSinceEpoch() == 1795040240,
                 "Waiting line did not give the stop of the sounding");
}

static bool aStationNeverReportedHasNoStart()
{
    SounderReport report;
    report.take(QLatin1String("STATUS NIC2 waiting 1795040115 1795040240"), moment());
    return check(!report.start(QLatin1String("cyprus1")).isValid(),
                 "Station never reported was not without a start");
}

static bool aCapturingLineGivesItsProgress()
{
    SounderReport report;
    report.take(QLatin1String("STATUS NIC2 capturing 0.4667 3"), moment());
    return check(qAbs(report.progress(QLatin1String("NIC2")) - 0.4667) < 1e-9,
                 "Capturing line did not give its progress");
}

static bool aVerdictEndsTheProgress()
{
    SounderReport report;
    report.take(QLatin1String("STATUS NIC2 capturing 0.93 0"), moment());
    report.take(QLatin1String("STATUS NIC2 clean 0 1562500000"), moment());
    return check(report.progress(QLatin1String("NIC2")) < 0.0,
                 "Verdict did not end the progress");
}

static bool aVerdictSurvivesTheNextWait()
{
    SounderReport report;
    report.take(QLatin1String("STATUS NIC2 degraded 4 1562500000"), moment());
    report.take(QLatin1String("STATUS NIC2 waiting 1795040415 1795040540"), moment());
    return check(report.verdict(QLatin1String("NIC2")) == QLatin1String("degraded"),
                 "Verdict did not survive the next wait");
}

static bool aFailedLineCountsAFailureForToday()
{
    SounderReport report;
    report.take(QLatin1String("STATUS NIC2 failed 0 0"), moment());
    report.take(QLatin1String("STATUS NIC2 clean 0 1562500000"), moment());
    return check(report.failures(moment().date()) == 1,
                 "Failed line did not count one failure for today");
}

static bool aFailureOfYesterdayDoesNotCountToday()
{
    SounderReport report;
    report.take(QLatin1String("STATUS NIC2 failed 0 0"), moment().addDays(-1));
    return check(report.failures(moment().date()) == 0,
                 "Failure of yesterday was counted today");
}

static bool aLockedGpsLineReportsLock()
{
    SounderReport report;
    report.take(QLatin1String("2026-12-01 19:02:11   GPS locked"), moment());
    return check(report.lock() == 1, "Locked GPS line did not report lock");
}

static bool aLostLockLineReportsNoLock()
{
    SounderReport report;
    report.take(QLatin1String("  GPS locked"), moment());
    report.take(QLatin1String("  GPS LOST LOCK"), moment());
    return check(report.lock() == 0, "Lost lock line did not report no lock");
}

static bool anUnlockedGpsdoUnderUsrpTimeReportsNoLock()
{
    SounderReport report;
    report.take(QLatin1String("  *** --time-from-usrp: GPSDO not locked; using this host's clock"), moment());
    return check(report.lock() == 0, "Unlocked GPSDO under --time-from-usrp did not report no lock");
}

static bool otherLinesLeaveLockUnknown()
{
    SounderReport report;
    report.take(QLatin1String("  radio clock set from the system clock: 2026-12-01 19:02:13 UTC"), moment());
    return check(report.lock() < 0, "Unrelated line did not leave lock unknown");
}

int main()
{
    const bool results[] = {
        aWaitingLineGivesTheStartOfTheSounding(),
        aWaitingLineGivesTheStopOfTheSounding(),
        aStationNeverReportedHasNoStart(),
        aCapturingLineGivesItsProgress(),
        aVerdictEndsTheProgress(),
        aVerdictSurvivesTheNextWait(),
        aFailedLineCountsAFailureForToday(),
        aFailureOfYesterdayDoesNotCountToday(),
        aLockedGpsLineReportsLock(),
        aLostLockLineReportsNoLock(),
        anUnlockedGpsdoUnderUsrpTimeReportsNoLock(),
        otherLinesLeaveLockUnknown(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_sounderreport: all passed\n");
    return 0;
}
