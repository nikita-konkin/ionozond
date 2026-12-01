#ifndef UNITSTATUS_H
#define UNITSTATUS_H

#include "unitlist.h"

#include <QDateTime>
#include <QHash>
#include <QList>
#include <QString>

/** One row of the panel's "Службы" section: the unit's name without its
 * .service or .timer suffix, the compact status text, and the tint level
 * (0 normal, 1 yellow, 2 red). */
struct UnitRow {
    QString name;
    QString text;
    int level;
};

/** The station's systemd units and what each is doing, read from the
 * KEY=VALUE blocks that `systemctl show` prints, and turned into the rows the
 * "Службы" panel draws. Every unit that is enabled or active becomes one row
 * -- a running service "✓ работает", a failed one "✗ сбой с <date>", a timer
 * "⏱ <last> <result> · след. <next>" whose result is the service its Unit=
 * names. Disabled and inactive units, and static services shown through their
 * timer, are left out. */
class UnitStatus final
{
public:
    UnitStatus(const QString &showText, const UnitList &list, const QDateTime &now);
    QList<UnitRow> rows() const;

private:
    struct Unit {
        QString activeState;
        QString result;
        QString unitFileState;
        QString unit;
        QDateTime lastTrigger;
        QDateTime nextElapse;
        QDateTime inactiveEnter;
    };

    bool shown(const QString &name, const Unit *unit) const;
    UnitRow rowFor(const QString &name, const Unit *unit) const;
    UnitRow serviceRow(const QString &name, const Unit *unit) const;
    UnitRow timerRow(const QString &name, const Unit *unit) const;
    QString fileStateOf(const QString &name, const Unit *unit) const;
    QString activeStateOf(const QString &name, const Unit *unit) const;
    bool triggeredByTimer(const QString &service) const;
    QString lastResult(const Unit *timer) const;

    QHash<QString, Unit> m_units;
    UnitList m_list;
    QDateTime m_now;
};

#endif
