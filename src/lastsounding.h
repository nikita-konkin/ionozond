#ifndef LASTSOUNDING_H
#define LASTSOUNDING_H

#include <QDateTime>
#include <QString>

/** One sounding of the archive, named by its capture stem, described from
 * what the sounder left of it: the station and start time in the stem, the
 * MUF and frequency band in its .lfp sidecar, and the size of the .h5
 * archive written for it. Whatever is missing on disk is shown as a dash. */
class LastSounding final
{
public:
    explicit LastSounding(const QString &stem);
    QString station() const;
    QDateTime start() const;
    QString detail() const;
    QString band() const;

private:
    QString m_stem;
};

#endif
