#include "receiver.h"

Receiver::Receiver(int backend, const QString &address, const StationDefaults &defaults)
    : m_backend(backend), m_address(address), m_defaults(defaults)
{
}

bool Receiver::hackrf() const
{
    return m_backend == 0 || m_backend == 3
           || (m_backend > 3 && m_defaults.value(QLatin1String("SOUNDER_ARGS")).contains(QLatin1String("--hackrf")));
}

QString Receiver::text() const
{
    if (hackrf() && m_backend != 3)
        return QString::fromUtf8("HackRF One · USB");
    const QString address = m_address.isEmpty() ? m_defaults.value(QLatin1String("RADIO_ADDR")) : m_address;
    return (m_backend == 3 ? QString::fromUtf8("HackRF One · время USRP ") : QString::fromUtf8("USRP N210 · "))
           + (address.isEmpty() ? QString::fromUtf8("—") : address);
}

bool Receiver::disciplined() const
{
    const QString args = m_defaults.value(QLatin1String("SOUNDER_ARGS"));
    return m_backend == 2 || m_backend == 3
           || (m_backend > 3 && !args.contains(QLatin1String("--no-gpsdo"))
               && (!args.contains(QLatin1String("--hackrf")) || args.contains(QLatin1String("--time-from-usrp"))));
}
