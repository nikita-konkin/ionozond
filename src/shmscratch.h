#ifndef SHMSCRATCH_H
#define SHMSCRATCH_H

#include <QString>

/** The RAM disk the HackRF backend records into before dechirping: how full
 * it is, and how many hackrf-<pid>.cs8 or .log files are left there by runs
 * whose process is gone. One such leftover is enough to cut every later
 * capture short, which is why the panel shows it. */
class ShmScratch final
{
public:
    explicit ShmScratch(const QString &path);
    int percent() const;
    int stale() const;

private:
    QString m_path;
};

#endif
