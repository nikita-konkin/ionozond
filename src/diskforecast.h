#ifndef DISKFORECAST_H
#define DISKFORECAST_H

#include <QtGlobal>

/** How many whole days the archive's disk lasts if it keeps filling at the
 * rate it has filled since midnight. Negative when today has written nothing
 * yet, since no rate can be told from that. */
class DiskForecast final
{
public:
    DiskForecast(qint64 free, qint64 written, qint64 elapsed);
    int days() const;

private:
    qint64 m_free;
    qint64 m_written;
    qint64 m_elapsed;
};

#endif
