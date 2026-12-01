#ifndef SOUNDERREPORT_H
#define SOUNDERREPORT_H

#include <QDateTime>
#include <QHash>
#include <QList>
#include <QString>
#include <QStringList>

/** What the sounder has said about itself since the console started: the
 * STATUS lines it prints on stdout, giving each station's recording window,
 * progress and verdict, and the GPS lines it prints and appends to chirp.log,
 * giving whether its GPSDO holds lock. Nothing here is guessed; a station or
 * a lock the sounder never mentioned stays unknown. */
class SounderReport final
{
public:
    SounderReport();
    void take(const QString &line, const QDateTime &now);
    QDateTime start(const QString &station) const;
    QDateTime stop(const QString &station) const;
    double progress(const QString &station) const;
    QString verdict(const QString &station) const;
    int failures(const QDate &day) const;
    int lock() const;

private:
    QHash<QString, QStringList> m_fields;
    QList<QDate> m_failures;
    int m_lock;
};

#endif
