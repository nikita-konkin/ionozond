#include "stationdefaults.h"

#include <QFile>

StationDefaults::StationDefaults(const QString &path)
    : m_path(path)
{
}

QString StationDefaults::value(const QString &key, const QString &fallback) const
{
    QFile file(m_path);
    if (!file.open(QIODevice::ReadOnly | QIODevice::Text))
        return fallback;
    while (!file.atEnd()) {
        const QString line = QString::fromUtf8(file.readLine());
        const int sign = line.indexOf(QLatin1Char('='));
        if (sign < 0 || line.trimmed().startsWith(QLatin1Char('#')) || line.left(sign).trimmed() != key)
            continue;
        const QString value = line.mid(sign + 1).trimmed();
        const bool quoted = value.size() >= 2 && value.at(0) == value.at(value.size() - 1)
                            && (value.at(0) == QLatin1Char('"') || value.at(0) == QLatin1Char('\''));
        return quoted ? value.mid(1, value.size() - 2) : value;
    }
    return fallback;
}
