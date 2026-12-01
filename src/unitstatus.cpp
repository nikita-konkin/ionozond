#include "unitstatus.h"

#include <QRegularExpression>
#include <QSet>

namespace {

const int MskOffset = 3 * 3600;

/* systemctl prints its timestamps in the host's timezone, MSK on the
 * stations (UTC+3, no daylight saving since 2014). Parse the wall time and
 * anchor it to UTC+3 so the instant compares with the panel's UTC clock. */
QDateTime parseTimestamp(const QString &value)
{
    if (value.isEmpty() || value == QLatin1String("n/a") || value == QLatin1String("0"))
        return QDateTime();
    const QRegularExpression re(QLatin1String("(\\d{4})-(\\d{2})-(\\d{2}) (\\d{2}):(\\d{2}):(\\d{2})"));
    const QRegularExpressionMatch m = re.match(value);
    if (!m.hasMatch())
        return QDateTime();
    const QDateTime msk(QDate(m.captured(1).toInt(), m.captured(2).toInt(), m.captured(3).toInt()),
                        QTime(m.captured(4).toInt(), m.captured(5).toInt(), m.captured(6).toInt()),
                        Qt::OffsetFromUTC, MskOffset);
    return msk.toUTC();
}

QString hhmm(const QDateTime &utc)
{
    return utc.toOffsetFromUtc(MskOffset).time().toString(QLatin1String("hh:mm"));
}

QString dayMonth(const QDateTime &utc)
{
    return utc.toOffsetFromUtc(MskOffset).date().toString(QLatin1String("dd.MM"));
}

QString displayName(const QString &name)
{
    const int dot = name.lastIndexOf(QLatin1Char('.'));
    return dot > 0 ? name.left(dot) : name;
}

bool isEnabled(const QString &fileState)
{
    return fileState == QLatin1String("enabled") || fileState == QLatin1String("enabled-runtime");
}

bool isActive(const QString &activeState)
{
    return activeState == QLatin1String("active") || activeState == QLatin1String("activating")
        || activeState == QLatin1String("reloading") || activeState == QLatin1String("deactivating");
}

}  // namespace

UnitStatus::UnitStatus(const QString &showText, const UnitList &list, const QDateTime &now)
    : m_list(list), m_now(now)
{
    const QStringList blocks = showText.split(QLatin1String("\n\n"), Qt::SkipEmptyParts);
    for (const QString &block : blocks) {
        Unit unit;
        QString name;
        const QStringList lines = block.split(QLatin1Char('\n'));
        for (const QString &line : lines) {
            const int eq = line.indexOf(QLatin1Char('='));
            if (eq < 0)
                continue;
            const QString key = line.left(eq).trimmed();
            const QString value = line.mid(eq + 1).trimmed();
            if (key == QLatin1String("Id"))
                name = value;
            else if (key == QLatin1String("ActiveState"))
                unit.activeState = value;
            else if (key == QLatin1String("Result"))
                unit.result = value;
            else if (key == QLatin1String("UnitFileState"))
                unit.unitFileState = value;
            else if (key == QLatin1String("Unit"))
                unit.unit = value;
            else if (key == QLatin1String("LastTriggerUSec"))
                unit.lastTrigger = parseTimestamp(value);
            else if (key == QLatin1String("NextElapseUSecRealtime"))
                unit.nextElapse = parseTimestamp(value);
            else if (key == QLatin1String("InactiveEnterTimestamp"))
                unit.inactiveEnter = parseTimestamp(value);
        }
        if (!name.isEmpty())
            m_units.insert(name, unit);
    }
}

QList<UnitRow> UnitStatus::rows() const
{
    QSet<QString> names;
    for (QHash<QString, Unit>::const_iterator it = m_units.constBegin();
         it != m_units.constEnd(); ++it)
        names.insert(it.key());
    const QStringList listed = m_list.names();
    for (const QString &name : listed)
        names.insert(name);
    QStringList sorted = names.values();
    sorted.sort();

    QList<UnitRow> rows;
    for (const QString &name : sorted) {
        const Unit *unit = 0;
        const QHash<QString, Unit>::const_iterator it = m_units.constFind(name);
        if (it != m_units.constEnd())
            unit = &it.value();
        if (!shown(name, unit))
            continue;
        rows.append(rowFor(name, unit));
    }
    return rows;
}

bool UnitStatus::shown(const QString &name, const Unit *unit) const
{
    const QString fileState = fileStateOf(name, unit);
    if (name.endsWith(QLatin1String(".service")) && fileState == QLatin1String("static")
            && triggeredByTimer(name))
        return false;
    const QString activeState = activeStateOf(name, unit);
    return isEnabled(fileState) || isActive(activeState) || activeState == QLatin1String("failed");
}

UnitRow UnitStatus::rowFor(const QString &name, const Unit *unit) const
{
    return name.endsWith(QLatin1String(".timer")) ? timerRow(name, unit) : serviceRow(name, unit);
}

UnitRow UnitStatus::serviceRow(const QString &name, const Unit *unit) const
{
    UnitRow row;
    row.name = displayName(name);
    const QString activeState = activeStateOf(name, unit);
    if (activeState == QLatin1String("failed")) {
        row.text = unit && unit->inactiveEnter.isValid()
                       ? QString::fromUtf8("✗ сбой с %1").arg(dayMonth(unit->inactiveEnter))
                       : QString::fromUtf8("✗ сбой");
        row.level = 2;
    } else if (activeState == QLatin1String("activating") || activeState == QLatin1String("reloading")
               || activeState == QLatin1String("deactivating")) {
        row.text = QString::fromUtf8("… запускается");
        row.level = 1;
    } else if (activeState == QLatin1String("active")) {
        row.text = QString::fromUtf8("✓ работает");
        row.level = 0;
    } else {
        row.text = QString::fromUtf8("—");
        row.level = 0;
    }
    return row;
}

UnitRow UnitStatus::timerRow(const QString &name, const Unit *unit) const
{
    UnitRow row;
    row.name = displayName(name);
    const QString result = lastResult(unit);
    const QString glyph = result == QLatin1String("success") ? QString::fromUtf8("✓")
                          : result.isEmpty() ? QString::fromUtf8("—")
                          : QString::fromUtf8("✗");
    const QDateTime last = unit ? unit->lastTrigger : QDateTime();
    const QDateTime next = unit ? unit->nextElapse : QDateTime();
    row.text = QString::fromUtf8("⏱ %1 %2 · след. %3")
                   .arg(last.isValid() ? hhmm(last) : QString::fromUtf8("—"))
                   .arg(glyph)
                   .arg(next.isValid() ? hhmm(next) : QString::fromUtf8("—"));
    row.level = result == QLatin1String("success") || result.isEmpty() ? 0 : 2;
    if (row.level == 0 && next.isValid() && next < m_now)
        row.level = 1;
    return row;
}

QString UnitStatus::fileStateOf(const QString &name, const Unit *unit) const
{
    const QString fromList = m_list.fileState(name);
    if (!fromList.isEmpty())
        return fromList;
    return unit ? unit->unitFileState : QString();
}

QString UnitStatus::activeStateOf(const QString &name, const Unit *unit) const
{
    if (unit && !unit->activeState.isEmpty())
        return unit->activeState;
    return m_list.activeState(name);
}

bool UnitStatus::triggeredByTimer(const QString &service) const
{
    for (QHash<QString, Unit>::const_iterator it = m_units.constBegin();
         it != m_units.constEnd(); ++it)
        if (it.key().endsWith(QLatin1String(".timer")) && it.value().unit == service)
            return true;
    return false;
}

QString UnitStatus::lastResult(const Unit *timer) const
{
    if (!timer)
        return QString();
    if (!timer->unit.isEmpty()) {
        const QHash<QString, Unit>::const_iterator it = m_units.constFind(timer->unit);
        if (it != m_units.constEnd() && !it.value().result.isEmpty())
            return it.value().result;
    }
    return timer->result;
}
