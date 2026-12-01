#ifndef STATIONUNITS_H
#define STATIONUNITS_H

#include <QHash>
#include <QString>

/** The few systemd units the console acts on or reasons about -- the sounder
 * and the site's agents -- read from the KEY=VALUE blocks that
 * `systemctl show -p Id,LoadState,ActiveState,Environment <units>` prints.
 * A unit is installed when systemd loaded it, and running from the moment it
 * starts until it has fully stopped, which for the sounder includes the
 * minutes it spends finishing a sounding after a stop. The environment is the
 * unit's own Environment= list, quoted values included. */
class StationUnits final
{
public:
    explicit StationUnits(const QString &showText);
    bool installed(const QString &unit) const;
    bool running(const QString &unit) const;
    QString state(const QString &unit) const;
    QString environment(const QString &unit, const QString &key) const;

private:
    QHash<QString, QHash<QString, QString> > m_units;
};

#endif
