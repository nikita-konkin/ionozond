#ifndef STATIONDEFAULTS_H
#define STATIONDEFAULTS_H

#include <QString>

/** The station's site settings in /etc/default/ionozond, read the way
 * tools/sounder.sh reads them: KEY=VALUE lines, comments and blanks skipped,
 * space around both trimmed and one layer of quotes removed. The console
 * shows the radio address the sounder will use from here when the operator
 * has not set one. */
class StationDefaults final
{
public:
    explicit StationDefaults(const QString &path);
    QString value(const QString &key, const QString &fallback = QString()) const;

private:
    QString m_path;
};

#endif
