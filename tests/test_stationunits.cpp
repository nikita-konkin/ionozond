#include "../src/stationunits.h"

#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static QString show()
{
    return QLatin1String(
        "Id=ionozond-sounder.service\n"
        "LoadState=loaded\n"
        "ActiveState=deactivating\n"
        "Environment=IONOZOND_SERVICE=1\n"
        "\n"
        "Id=chirp-agent.service\n"
        "LoadState=loaded\n"
        "ActiveState=active\n"
        "Environment=AGENT_CONFIG=/home/samsung/agent.json \"NOTE=two words\"\n"
        "\n"
        "Id=chirp-live.service\n"
        "LoadState=not-found\n"
        "ActiveState=inactive\n"
        "Environment=\n");
}

static bool aLoadedUnitIsInstalled()
{
    return check(StationUnits(show()).installed(QLatin1String("ionozond-sounder.service")),
                 "Loaded unit was not installed");
}

static bool aNotFoundUnitIsNotInstalled()
{
    return check(!StationUnits(show()).installed(QLatin1String("chirp-live.service")),
                 "Not found unit was installed");
}

static bool aUnitNeverListedIsNotInstalled()
{
    return check(!StationUnits(show()).installed(QLatin1String("chirp-rx.service")),
                 "Unit never listed was installed");
}

static bool aStoppingUnitStillRuns()
{
    return check(StationUnits(show()).running(QLatin1String("ionozond-sounder.service")),
                 "Stopping unit did not still run");
}

static bool anInactiveUnitDoesNotRun()
{
    return check(!StationUnits(show()).running(QLatin1String("chirp-live.service")),
                 "Inactive unit ran");
}

static bool theActiveStateIsKept()
{
    return check(StationUnits(show()).state(QLatin1String("ionozond-sounder.service"))
                     == QLatin1String("deactivating"),
                 "Active state was not kept");
}

static bool anEnvironmentValueIsFound()
{
    return check(StationUnits(show()).environment(QLatin1String("chirp-agent.service"),
                                                  QLatin1String("AGENT_CONFIG"))
                     == QLatin1String("/home/samsung/agent.json"),
                 "Environment value was not found");
}

static bool aQuotedEnvironmentValueKeepsItsSpace()
{
    return check(StationUnits(show()).environment(QLatin1String("chirp-agent.service"),
                                                  QLatin1String("NOTE"))
                     == QLatin1String("two words"),
                 "Quoted environment value did not keep its space");
}

int main()
{
    const bool results[] = {
        aLoadedUnitIsInstalled(),
        aNotFoundUnitIsNotInstalled(),
        aUnitNeverListedIsNotInstalled(),
        aStoppingUnitStillRuns(),
        anInactiveUnitDoesNotRun(),
        theActiveStateIsKept(),
        anEnvironmentValueIsFound(),
        aQuotedEnvironmentValueKeepsItsSpace(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_stationunits: all passed\n");
    return 0;
}
