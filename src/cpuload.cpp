#include "cpuload.h"

#include <QFile>
#include <QStringList>

CpuLoad::CpuLoad(const QString &path)
    : m_path(path), m_total(0), m_idle(0)
{
    sample();
}

double CpuLoad::sample()
{
    QFile file(m_path);
    if (!file.open(QIODevice::ReadOnly | QIODevice::Text))
        return -1.0;
    const QStringList parts = QString::fromLatin1(file.readLine()).split(QLatin1Char(' '), Qt::SkipEmptyParts);
    if (parts.size() < 5 || parts.at(0) != QLatin1String("cpu"))
        return -1.0;
    qulonglong total = 0;
    for (int i = 1; i < parts.size(); ++i)
        total += parts.at(i).toULongLong();
    const qulonglong idle = parts.at(4).toULongLong();
    const double span = total > m_total ? double(total - m_total) : 0.0;
    const double rest = idle > m_idle ? double(idle - m_idle) : 0.0;
    m_total = total;
    m_idle = idle;
    return span > 0.0 ? qBound(0.0, 100.0 * (span - rest) / span, 100.0) : 0.0;
}
