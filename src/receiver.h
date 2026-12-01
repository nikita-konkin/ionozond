#ifndef RECEIVER_H
#define RECEIVER_H

#include "stationdefaults.h"

#include <QString>

/** The receiver the sounder runs on, as the console will launch it: the
 * backend chosen in the parameters dialog, in the order of its combo box,
 * with the address typed there or else RADIO_ADDR from the station defaults.
 * The last backend leaves everything to SOUNDER_ARGS in those defaults, so
 * it is read from there. Disciplined means the sounder takes its clock from
 * a GPSDO and logs whether it holds lock. */
class Receiver final
{
public:
    Receiver(int backend, const QString &address, const StationDefaults &defaults);
    QString text() const;
    bool disciplined() const;

private:
    bool hackrf() const;
    int m_backend;
    QString m_address;
    StationDefaults m_defaults;
};

#endif
