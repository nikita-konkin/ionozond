#ifndef CPULOAD_H
#define CPULOAD_H

#include <QString>

/** The share of all CPU time this host spent busy between two readings of
 * the first line of /proc/stat, the same reading the console's CPU panel has
 * always taken. Negative when the file cannot be read. */
class CpuLoad final
{
public:
    explicit CpuLoad(const QString &path);
    double sample();

private:
    QString m_path;
    qulonglong m_total;
    qulonglong m_idle;
};

#endif
