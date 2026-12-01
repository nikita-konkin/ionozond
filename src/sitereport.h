#ifndef SITEREPORT_H
#define SITEREPORT_H

#include <QByteArray>
#include <QDateTime>
#include <QString>

/** What the site knows about this station, from the JSON its GET /stations
 * answers: how long ago the station's last report arrived, measured from the
 * report's own timestamp, and whether the site calls the station healthy.
 * Shown as the panel's "Сайт" line; red once the last report is ten minutes
 * old or there is none, yellow when it is fresh but the site is unhappy. */
class SiteReport final
{
public:
    SiteReport(const QByteArray &json, const QString &station, const QDateTime &now);
    qint64 age() const;
    QString text() const;
    int level() const;

private:
    bool m_parsed;
    bool m_listed;
    bool m_healthy;
    qint64 m_age;
};

#endif
