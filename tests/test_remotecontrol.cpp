#include "../src/remotecontrol.h"

#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static bool everythingInPlaceTurnsItOn()
{
    return check(RemoteControl(true, true, QLatin1String("ionozond-sounder.service"), 212).on(),
                 "Everything in place did not turn it on");
}

static bool aTargetWithoutSuffixStillCounts()
{
    return check(RemoteControl(true, true, QLatin1String("ionozond-sounder"), 47).on(),
                 "Target without suffix did not count");
}

static bool aSounderOutsideSystemdTurnsItOff()
{
    return check(RemoteControl(false, true, QLatin1String("ionozond-sounder.service"), 31).text()
                     == QString::fromUtf8("Удалённое управление: выкл · зонд не установлен как служба"),
                 "Sounder outside systemd did not turn it off");
}

static bool aStoppedAgentTurnsItOff()
{
    return check(RemoteControl(true, false, QLatin1String("ionozond-sounder.service"), 31).text()
                     == QString::fromUtf8("Удалённое управление: выкл · агент сайта не запущен"),
                 "Stopped agent did not turn it off");
}

static bool anAgentAimedElsewhereNamesItsTarget()
{
    return check(RemoteControl(true, true, QLatin1String("chirp-rx.service"), 31).text()
                     == QString::fromUtf8("Удалённое управление: выкл · агент управляет chirp-rx.service"),
                 "Agent aimed elsewhere did not name its target");
}

static bool anAgentWithoutTargetSaysSo()
{
    return check(RemoteControl(true, true, QString(), 31).text()
                     == QString::fromUtf8("Удалённое управление: выкл · у агента нет цели"),
                 "Agent without target did not say so");
}

static bool aStaleSiteTurnsItOff()
{
    return check(!RemoteControl(true, true, QLatin1String("ionozond-sounder.service"), 600).on(),
                 "Stale site did not turn it off");
}

static bool anUnknownSiteAgeTurnsItOff()
{
    return check(RemoteControl(true, true, QLatin1String("ionozond-sounder.service"), -1).text()
                     == QString::fromUtf8("Удалённое управление: выкл · сайт не получает отчёты"),
                 "Unknown site age did not turn it off");
}

static bool theOnTextSaysTheSiteControlsTheService()
{
    return check(RemoteControl(true, true, QLatin1String("ionozond-sounder.service"), 5).text()
                     == QString::fromUtf8("Удалённое управление: вкл · сайт управляет службой"),
                 "On text did not say the site controls the service");
}

int main()
{
    const bool results[] = {
        everythingInPlaceTurnsItOn(),
        aTargetWithoutSuffixStillCounts(),
        aSounderOutsideSystemdTurnsItOff(),
        aStoppedAgentTurnsItOff(),
        anAgentAimedElsewhereNamesItsTarget(),
        anAgentWithoutTargetSaysSo(),
        aStaleSiteTurnsItOff(),
        anUnknownSiteAgeTurnsItOff(),
        theOnTextSaysTheSiteControlsTheService(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_remotecontrol: all passed\n");
    return 0;
}
