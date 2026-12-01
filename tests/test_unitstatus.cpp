#include "../src/unitstatus.h"

#include <QDateTime>
#include <QList>
#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static QDateTime now()
{
    return QDateTime(QDate(2026, 12, 2), QTime(0, 20, 0), Qt::UTC);
}

static const UnitRow *find(const QList<UnitRow> &rows, const QString &name)
{
    for (int i = 0; i < rows.size(); ++i)
        if (rows.at(i).name == name)
            return &rows.at(i);
    return 0;
}

static bool aRunningServiceIsShownAsWorking()
{
    UnitList list;
    UnitStatus status(QLatin1String(
        "Id=chirp-agent.service\n"
        "ActiveState=active\n"
        "SubState=running\n"
        "UnitFileState=enabled\n"
        "ActiveEnterTimestamp=Tue 2026-11-24 00:56:01 MSK\n"
        "InactiveEnterTimestamp=Tue 2026-11-24 00:56:01 MSK\n"
        "Result=success\n"),
        list, now());
    const QList<UnitRow> rows = status.rows();
    const UnitRow *row = find(rows, QLatin1String("chirp-agent"));
    return check(row && row->text == QString::fromUtf8("✓ работает"),
                 "Running service was not shown as working");
}

static bool aWaitingTimerShowsItsLastRunAndNext()
{
    UnitList list;
    UnitStatus status(QLatin1String(
        "Id=chirp-archive-sync.timer\n"
        "ActiveState=active\n"
        "SubState=waiting\n"
        "UnitFileState=enabled\n"
        "Unit=chirp-archive-sync.service\n"
        "NextElapseUSecRealtime=Wed 2026-12-02 05:00:00 MSK\n"
        "LastTriggerUSec=Wed 2026-12-02 00:13:50 MSK\n"
        "Result=success\n"),
        list, now());
    const QList<UnitRow> rows = status.rows();
    const UnitRow *row = find(rows, QLatin1String("chirp-archive-sync"));
    return check(row && row->text == QString::fromUtf8("⏱ 00:13 ✓ · след. 05:00"),
                 "Waiting timer did not show its last run and next");
}

static bool aFailedServiceShowsItsFailureDate()
{
    UnitList list;
    UnitStatus status(QLatin1String(
        "Id=ionozond-sounder.service\n"
        "ActiveState=failed\n"
        "SubState=failed\n"
        "UnitFileState=enabled\n"
        "ActiveEnterTimestamp=\n"
        "InactiveEnterTimestamp=Thu 2026-11-18 09:27:20 MSK\n"
        "Result=exit-code\n"),
        list, now());
    const QList<UnitRow> rows = status.rows();
    const UnitRow *row = find(rows, QLatin1String("ionozond-sounder"));
    return check(row && row->text == QString::fromUtf8("✗ сбой с 18.11"),
                 "Failed service did not show its failure date");
}

static bool aFailedServiceIsRed()
{
    UnitList list;
    UnitStatus status(QLatin1String(
        "Id=ionozond-sounder.service\n"
        "ActiveState=failed\n"
        "SubState=failed\n"
        "UnitFileState=enabled\n"
        "ActiveEnterTimestamp=\n"
        "InactiveEnterTimestamp=Thu 2026-11-18 09:27:20 MSK\n"
        "Result=exit-code\n"),
        list, now());
    const QList<UnitRow> rows = status.rows();
    const UnitRow *row = find(rows, QLatin1String("ionozond-sounder"));
    return check(row && row->level == 2, "Failed service was not red");
}

static bool aTimerWhoseServiceFailedIsRed()
{
    UnitList list;
    UnitStatus status(QLatin1String(
        "Id=ionozond-nas.timer\n"
        "ActiveState=active\n"
        "SubState=waiting\n"
        "UnitFileState=enabled\n"
        "Unit=ionozond-nas.service\n"
        "NextElapseUSecRealtime=\n"
        "LastTriggerUSec=Wed 2026-12-02 00:09:49 MSK\n"
        "Result=success\n"
        "\n"
        "Id=ionozond-nas.service\n"
        "ActiveState=failed\n"
        "SubState=failed\n"
        "UnitFileState=static\n"
        "ActiveEnterTimestamp=\n"
        "InactiveEnterTimestamp=Wed 2026-12-02 00:10:30 MSK\n"
        "Result=exit-code\n"),
        list, now());
    const QList<UnitRow> rows = status.rows();
    const UnitRow *row = find(rows, QLatin1String("ionozond-nas"));
    return check(row && row->text == QString::fromUtf8("⏱ 00:09 ✗ · след. —") && row->level == 2,
                 "Timer whose service failed was not shown red as failed");
}

static bool aDisabledInactiveServiceIsHidden()
{
    UnitList list;
    list.takeListUnitFiles(QLatin1String("chirp-live.service disabled enabled\n"));
    UnitStatus status(QLatin1String(""), list, now());
    const QList<UnitRow> rows = status.rows();
    return check(!find(rows, QLatin1String("chirp-live")),
                 "Disabled inactive service was shown");
}

static bool anOverdueTimerIsYellow()
{
    UnitList list;
    UnitStatus status(QLatin1String(
        "Id=chirp-archive-sync.timer\n"
        "ActiveState=active\n"
        "SubState=waiting\n"
        "UnitFileState=enabled\n"
        "Unit=chirp-archive-sync.service\n"
        "NextElapseUSecRealtime=Wed 2026-12-02 00:19:01 MSK\n"
        "LastTriggerUSec=Wed 2026-12-02 00:13:50 MSK\n"
        "Result=success\n"),
        list, now());
    const QList<UnitRow> rows = status.rows();
    const UnitRow *row = find(rows, QLatin1String("chirp-archive-sync"));
    return check(row && row->level == 1, "Overdue timer was not yellow");
}

static bool aStaticServiceIsShownThroughItsTimer()
{
    UnitList list;
    UnitStatus status(QLatin1String(
        "Id=ionozond-nas.service\n"
        "ActiveState=activating\n"
        "SubState=start\n"
        "UnitFileState=static\n"
        "ActiveEnterTimestamp=\n"
        "InactiveEnterTimestamp=Tue 2026-12-01 23:10:29 MSK\n"
        "Result=success\n"
        "\n"
        "Id=ionozond-nas.timer\n"
        "ActiveState=active\n"
        "SubState=running\n"
        "UnitFileState=enabled\n"
        "Unit=ionozond-nas.service\n"
        "NextElapseUSecRealtime=\n"
        "LastTriggerUSec=Wed 2026-12-02 00:09:49 MSK\n"
        "Result=success\n"),
        list, now());
    const QList<UnitRow> rows = status.rows();
    const UnitRow *row = find(rows, QLatin1String("ionozond-nas"));
    return check(row && row->text == QString::fromUtf8("⏱ 00:09 ✓ · след. —"),
                 "Static service was not shown through its timer");
}

static bool anActivatingServiceIsYellow()
{
    UnitList list;
    UnitStatus status(QLatin1String(
        "Id=chirp-agent.service\n"
        "ActiveState=activating\n"
        "SubState=start\n"
        "UnitFileState=enabled\n"
        "ActiveEnterTimestamp=\n"
        "InactiveEnterTimestamp=\n"
        "Result=success\n"),
        list, now());
    const QList<UnitRow> rows = status.rows();
    const UnitRow *row = find(rows, QLatin1String("chirp-agent"));
    return check(row && row->level == 1 && row->text == QString::fromUtf8("… запускается"),
                 "Activating service was not yellow");
}

static bool anEnabledButInactiveServiceIsShownAsIdle()
{
    UnitList list;
    list.takeListUnitFiles(QLatin1String("chirp-agent.service enabled enabled\n"));
    UnitStatus status(QLatin1String(""), list, now());
    const QList<UnitRow> rows = status.rows();
    const UnitRow *row = find(rows, QLatin1String("chirp-agent"));
    return check(row && row->text == QString::fromUtf8("—") && row->level == 0,
                 "Enabled but inactive service was not shown as idle");
}

int main()
{
    const bool results[] = {
        aRunningServiceIsShownAsWorking(),
        aWaitingTimerShowsItsLastRunAndNext(),
        aFailedServiceShowsItsFailureDate(),
        aFailedServiceIsRed(),
        aTimerWhoseServiceFailedIsRed(),
        aDisabledInactiveServiceIsHidden(),
        anOverdueTimerIsYellow(),
        aStaticServiceIsShownThroughItsTimer(),
        anActivatingServiceIsYellow(),
        anEnabledButInactiveServiceIsShownAsIdle(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_unitstatus: all passed\n");
    return 0;
}
