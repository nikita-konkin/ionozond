#include "diskforecast.h"

DiskForecast::DiskForecast(qint64 free, qint64 written, qint64 elapsed)
    : m_free(free), m_written(written), m_elapsed(elapsed)
{
}

int DiskForecast::days() const
{
    if (m_written <= 0 || m_elapsed <= 0)
        return -1;
    return int(double(m_free) / (double(m_written) * 86400.0 / double(m_elapsed)));
}
