#include "../src/radioaddress.h"
#include "../src/sounderenvironment.h"

#include <QProcessEnvironment>
#include <cstdio>

static bool theRadioAddressAcceptsAnIpv4Address()
{
    const bool ok = RadioAddress().isValid(QLatin1String("192.168.10.2"));
    if (!ok) std::printf("FAIL: Valid IPv4 address was not accepted\n");
    return ok;
}

static bool theRadioAddressRejectsMalformedAddresses()
{
    const RadioAddress validator;
    const bool ok = !validator.isValid(QLatin1String("192.168.10.300"))
        && !validator.isValid(QLatin1String("bad host!"));
    if (!ok) std::printf("FAIL: Malformed radio address was not refused\n");
    return ok;
}

static bool theRadioAddressAcceptsAnEmptyValue()
{
    const bool ok = RadioAddress().isValid(QString());
    if (!ok) std::printf("FAIL: Empty radio address was not accepted\n");
    return ok;
}

static bool theSounderEnvironmentSetsRadioAddressOnlyWhenConfigured()
{
    const QProcessEnvironment unset = sounderEnvironmentWithRadioAddress(
        QProcessEnvironment(), QString());
    const QProcessEnvironment set = sounderEnvironmentWithRadioAddress(
        QProcessEnvironment(), QLatin1String("192.168.10.2"));
    const bool ok = !unset.contains(QLatin1String("RADIO_ADDR"))
        && set.value(QLatin1String("RADIO_ADDR")) == QLatin1String("192.168.10.2");
    if (!ok) std::printf("FAIL: Sounder environment did not conditionally carry RADIO_ADDR\n");
    return ok;
}

int main()
{
    const bool ipv4 = theRadioAddressAcceptsAnIpv4Address();
    const bool malformed = theRadioAddressRejectsMalformedAddresses();
    const bool empty = theRadioAddressAcceptsAnEmptyValue();
    const bool environment = theSounderEnvironmentSetsRadioAddressOnlyWhenConfigured();
    return ipv4 && malformed && empty && environment ? 0 : 1;
}
