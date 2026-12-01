#ifndef UNITLIST_H
#define UNITLIST_H

#include <QHash>
#include <QString>
#include <QStringList>

/** The systemd units the panel watches, as the two listings name them:
 * `systemctl list-units --all --plain --no-legend` names every loaded unit
 * and its active state, and `systemctl list-unit-files --no-legend` names
 * every unit file and whether it is enabled, static or disabled. A unit that
 * only list-unit-files knows was never loaded, so it reads as inactive. */
class UnitList final
{
public:
    UnitList();
    void takeListUnits(const QString &text);
    void takeListUnitFiles(const QString &text);
    QStringList names() const;
    QString fileState(const QString &name) const;
    QString activeState(const QString &name) const;

private:
    QHash<QString, QString> m_file;
    QHash<QString, QString> m_active;
};

#endif
