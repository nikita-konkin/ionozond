#ifndef NASCOPY_H
#define NASCOPY_H

#include <QDateTime>
#include <QString>
#include <QStringList>

/** Today's copy of the archive on the NAS, as tools/nas_sync.py leaves it in
 * <destination>/<yyyy.MM.dd>/, when the destination is a directory this host
 * can see. The sync keeps no state of its own, so this reads the copy itself:
 * the newest product that reached it, the products of today still only
 * local, and whether any of them has waited more than two hours. A
 * destination on another host gives nothing, rather than a guess. */
class NasCopy final
{
public:
    NasCopy(const QString &destination, const QString &day);
    QDateTime last() const;
    int pending(const QString &local) const;
    bool behind(const QString &local, const QDateTime &now) const;

private:
    bool visible() const;
    QStringList waiting(const QString &local) const;
    QString m_destination;
    QString m_day;
};

#endif
