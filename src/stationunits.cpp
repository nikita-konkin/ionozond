#include "stationunits.h"

#include <QStringList>

namespace {

QStringList words(const QString &text)
{
    QStringList out;
    QString word;
    bool quoted = false;
    for (const QChar c : text) {
        if (c == QLatin1Char('"'))
            quoted = !quoted;
        else if (c == QLatin1Char(' ') && !quoted) {
            if (!word.isEmpty())
                out << word;
            word.clear();
        } else
            word += c;
    }
    if (!word.isEmpty())
        out << word;
    return out;
}

}

StationUnits::StationUnits(const QString &showText)
{
    const QStringList blocks = showText.split(QLatin1String("\n\n"), Qt::SkipEmptyParts);
    for (const QString &block : blocks) {
        QHash<QString, QString> fields;
        const QStringList lines = block.split(QLatin1Char('\n'));
        for (const QString &line : lines) {
            const int eq = line.indexOf(QLatin1Char('='));
            if (eq > 0)
                fields.insert(line.left(eq).trimmed(), line.mid(eq + 1).trimmed());
        }
        if (!fields.value(QLatin1String("Id")).isEmpty())
            m_units.insert(fields.value(QLatin1String("Id")), fields);
    }
}

bool StationUnits::installed(const QString &unit) const
{
    return m_units.value(unit).value(QLatin1String("LoadState")) == QLatin1String("loaded");
}

bool StationUnits::running(const QString &unit) const
{
    const QString now = state(unit);
    return now == QLatin1String("active") || now == QLatin1String("activating")
        || now == QLatin1String("reloading") || now == QLatin1String("deactivating");
}

QString StationUnits::state(const QString &unit) const
{
    return m_units.value(unit).value(QLatin1String("ActiveState"));
}

QString StationUnits::environment(const QString &unit, const QString &key) const
{
    const QStringList pairs = words(m_units.value(unit).value(QLatin1String("Environment")));
    const QString prefix = key + QLatin1Char('=');
    for (const QString &pair : pairs)
        if (pair.startsWith(prefix))
            return pair.mid(prefix.size());
    return QString();
}
