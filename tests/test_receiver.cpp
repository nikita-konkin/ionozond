#include "../src/receiver.h"
#include "../src/stationdefaults.h"

#include <QFile>
#include <QTemporaryDir>
#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static StationDefaults defaults(const QTemporaryDir &dir, const char *text)
{
    QFile file(dir.filePath(QLatin1String("ionozond")));
    file.open(QIODevice::WriteOnly);
    file.write(text);
    return StationDefaults(file.fileName());
}

static bool anN210ShowsTheConfiguredAddress()
{
    QTemporaryDir dir;
    return check(Receiver(2, QLatin1String("10.7.3.41"), defaults(dir, "RADIO_ADDR=192.168.10.2\n")).text()
                     == QString::fromUtf8("USRP N210 · 10.7.3.41"),
                 "N210 did not show the configured address");
}

static bool anN210WithoutAddressShowsTheStationDefault()
{
    QTemporaryDir dir;
    return check(Receiver(1, QString(), defaults(dir, "RADIO_ADDR=\"192.168.10.7\"\n")).text()
                     == QString::fromUtf8("USRP N210 · 192.168.10.7"),
                 "N210 without address did not show the station default");
}

static bool anN210WithNoAddressAnywhereShowsADash()
{
    QTemporaryDir dir;
    return check(Receiver(1, QString(), defaults(dir, "JUMBO=4000\n")).text() == QString::fromUtf8("USRP N210 · —"),
                 "N210 with no address anywhere did not show a dash");
}

static bool aHackrfIsShownOnUsb()
{
    QTemporaryDir dir;
    return check(Receiver(0, QLatin1String("10.7.3.41"), defaults(dir, "")).text() == QString::fromUtf8("HackRF One · USB"),
                 "HackRF was not shown on USB");
}

static bool theN210WithGpsdoIsDisciplined()
{
    QTemporaryDir dir;
    return check(Receiver(2, QString(), defaults(dir, "")).disciplined(), "N210 with GPSDO was not disciplined");
}

static bool thePlainN210IsNotDisciplined()
{
    QTemporaryDir dir;
    return check(!Receiver(1, QString(), defaults(dir, "")).disciplined(), "Plain N210 was disciplined");
}

static bool aConfiguredHackrfIsNamedFromTheStationArguments()
{
    QTemporaryDir dir;
    return check(Receiver(4, QString(), defaults(dir, "SOUNDER_ARGS=\"--hackrf --hackrf-gain 24\"\n")).text()
                     == QString::fromUtf8("HackRF One · USB"),
                 "Configured HackRF was not named from the station arguments");
}

static bool aConfiguredReceiverWithoutGpsdoIsNotDisciplined()
{
    QTemporaryDir dir;
    return check(!Receiver(4, QString(), defaults(dir, "SOUNDER_ARGS=\"--no-gpsdo --buffers 32\"\n")).disciplined(),
                 "Configured receiver without GPSDO was disciplined");
}

int main()
{
    const bool results[] = {
        anN210ShowsTheConfiguredAddress(),
        anN210WithoutAddressShowsTheStationDefault(),
        anN210WithNoAddressAnywhereShowsADash(),
        aHackrfIsShownOnUsb(),
        theN210WithGpsdoIsDisciplined(),
        thePlainN210IsNotDisciplined(),
        aConfiguredHackrfIsNamedFromTheStationArguments(),
        aConfiguredReceiverWithoutGpsdoIsNotDisciplined(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_receiver: all passed\n");
    return 0;
}
