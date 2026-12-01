#include "../src/unitlist.h"

#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static bool listUnitFilesKeepsTheEnabledState()
{
    UnitList list;
    list.takeListUnitFiles(QLatin1String(
        "chirp-agent.service enabled enabled\n"
        "ionozond-nas.service static -\n"
        "chirp-live.service disabled enabled\n"));
    return check(list.fileState(QLatin1String("chirp-agent.service")) == QLatin1String("enabled"),
                 "list-unit-files did not keep the enabled state");
}

static bool listUnitFilesKeepsTheStaticState()
{
    UnitList list;
    list.takeListUnitFiles(QLatin1String("ionozond-nas.service static -\n"));
    return check(list.fileState(QLatin1String("ionozond-nas.service")) == QLatin1String("static"),
                 "list-unit-files did not keep the static state");
}

static bool listUnitsKeepsTheActiveState()
{
    UnitList list;
    list.takeListUnits(QLatin1String("chirp-agent.service loaded active running the station agent\n"));
    return check(list.activeState(QLatin1String("chirp-agent.service")) == QLatin1String("active"),
                 "list-units did not keep the active state");
}

static bool aUnitOnlyInFilesHasNoActiveState()
{
    UnitList list;
    list.takeListUnitFiles(QLatin1String("chirp-live.service disabled enabled\n"));
    return check(list.activeState(QLatin1String("chirp-live.service")).isEmpty(),
                 "A unit only in list-unit-files had an active state");
}

static bool namesAreTheSortedUnion()
{
    UnitList list;
    list.takeListUnitFiles(QLatin1String(
        "ionozond-nas.service static -\n"
        "chirp-agent.service enabled enabled\n"));
    list.takeListUnits(QLatin1String("ionozond-prune.timer loaded active waiting hourly\n"));
    const QStringList names = list.names();
    return check(names == (QStringList()
        << QLatin1String("chirp-agent.service")
        << QLatin1String("ionozond-nas.service")
        << QLatin1String("ionozond-prune.timer")),
                 "Names were not the sorted union");
}

int main()
{
    const bool results[] = {
        listUnitFilesKeepsTheEnabledState(),
        listUnitFilesKeepsTheStaticState(),
        listUnitsKeepsTheActiveState(),
        aUnitOnlyInFilesHasNoActiveState(),
        namesAreTheSortedUnion(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_unitlist: all passed\n");
    return 0;
}
