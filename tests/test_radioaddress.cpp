#include "../src/radioaddress.h"
#include "../src/sounderenvironment.h"

#include <QProcessEnvironment>
#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static bool anIpv4AddressIsAccepted()
{
    return check(RadioAddress().isValid(QLatin1String("192.168.10.2")),
                 "Valid IPv4 address was not accepted");
}

static bool anIpv4AddressWithAnOctetAbove255IsRefused()
{
    return check(!RadioAddress().isValid(QLatin1String("192.168.10.300")),
                 "IPv4 address with octet 300 was not refused");
}

static bool aHostNameIsAccepted()
{
    return check(RadioAddress().isValid(QLatin1String("n210-yo.lab")),
                 "Valid host name was not accepted");
}

static bool aHostNameWithASpaceIsRefused()
{
    return check(!RadioAddress().isValid(QLatin1String("bad host!")),
                 "Host name with a space was not refused");
}

static bool anEmptyAddressIsAccepted()
{
    return check(RadioAddress().isValid(QString()),
                 "Empty radio address was not accepted");
}

static bool theSounderEnvironmentCarriesAConfiguredAddress()
{
    return check(sounderEnvironmentWithRadioAddress(QProcessEnvironment(), QLatin1String("10.7.3.41"))
                     .value(QLatin1String("RADIO_ADDR")) == QLatin1String("10.7.3.41"),
                 "Sounder environment did not carry the configured RADIO_ADDR");
}

static bool theSounderEnvironmentLeavesRadioAddrUnsetWhenEmpty()
{
    return check(!sounderEnvironmentWithRadioAddress(QProcessEnvironment(), QString())
                      .contains(QLatin1String("RADIO_ADDR")),
                 "Sounder environment set RADIO_ADDR although no address was configured");
}

int main()
{
    const bool results[] = {
        anIpv4AddressIsAccepted(),
        anIpv4AddressWithAnOctetAbove255IsRefused(),
        aHostNameIsAccepted(),
        aHostNameWithASpaceIsRefused(),
        anEmptyAddressIsAccepted(),
        theSounderEnvironmentCarriesAConfiguredAddress(),
        theSounderEnvironmentLeavesRadioAddrUnsetWhenEmpty(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_radioaddress: all passed\n");
    return 0;
}
