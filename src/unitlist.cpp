#include "unitlist.h"

#include <QSet>

UnitList::UnitList()
{
}

void UnitList::takeListUnits(const QString &text)
{
    const QStringList lines = text.split(QLatin1Char('\n'));
    for (const QString &line : lines) {
        const QStringList fields = line.trimmed().split(QLatin1Char(' '), Qt::SkipEmptyParts);
        if (fields.size() < 3)
            continue;
        m_active.insert(fields.at(0), fields.at(2));
    }
}

void UnitList::takeListUnitFiles(const QString &text)
{
    const QStringList lines = text.split(QLatin1Char('\n'));
    for (const QString &line : lines) {
        const QStringList fields = line.trimmed().split(QLatin1Char(' '), Qt::SkipEmptyParts);
        if (fields.size() < 2)
            continue;
        m_file.insert(fields.at(0), fields.at(1));
    }
}

QStringList UnitList::names() const
{
    QSet<QString> all;
    for (QHash<QString, QString>::const_iterator it = m_file.constBegin();
         it != m_file.constEnd(); ++it)
        all.insert(it.key());
    for (QHash<QString, QString>::const_iterator it = m_active.constBegin();
         it != m_active.constEnd(); ++it)
        all.insert(it.key());
    QStringList out = all.values();
    out.sort();
    return out;
}

QString UnitList::fileState(const QString &name) const
{
    return m_file.value(name);
}

QString UnitList::activeState(const QString &name) const
{
    return m_active.value(name);
}
