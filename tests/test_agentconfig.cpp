#include "../src/agentconfig.h"

#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static QByteArray json()
{
    return QByteArray(
        "{\"station\": \"yoshkar-ola-2\", \"server_url\": \"https://iono.example.org:8443/api/\","
        " \"token\": \"s3cr3t-Qx81\", \"target\": \"ionozond-sounder.service\","
        " \"units\": [\"ionozond-sounder.service\", \"chirp-live.service\"]}");
}

static bool theStationIsRead()
{
    return check(AgentConfig(json()).station() == QLatin1String("yoshkar-ola-2"),
                 "Station was not read");
}

static bool theTargetIsRead()
{
    return check(AgentConfig(json()).target() == QLatin1String("ionozond-sounder.service"),
                 "Target was not read");
}

static bool theStationsAddressHasNoDoubleSlash()
{
    return check(AgentConfig(json()).stations()
                     == QUrl(QLatin1String("https://iono.example.org:8443/api/stations")),
                 "Stations address had a double slash");
}

static bool aConfigWithoutServerHasNoStationsAddress()
{
    return check(AgentConfig(QByteArray("{\"station\": \"zbook\"}")).stations().isEmpty(),
                 "Config without server had a stations address");
}

static bool brokenJsonGivesNoStation()
{
    return check(AgentConfig(QByteArray("{\"station\": \"zbo")).station().isEmpty(),
                 "Broken JSON gave a station");
}

int main()
{
    const bool results[] = {
        theStationIsRead(),
        theTargetIsRead(),
        theStationsAddressHasNoDoubleSlash(),
        aConfigWithoutServerHasNoStationsAddress(),
        brokenJsonGivesNoStation(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_agentconfig: all passed\n");
    return 0;
}
