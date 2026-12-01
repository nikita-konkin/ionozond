#ifndef SOUNDERENVFILE_H
#define SOUNDERENVFILE_H

#include <QString>

/** The receiver and radio address chosen in the console's parameters dialog,
 * kept in a small KEY=VALUE file that ionozond-sounder.service reads through
 * EnvironmentFile=, after /etc/default/ionozond, so the service sounds with the
 * radio the operator chose. The file lives in the console user's
 * ~/.config/dsChirp, beside config.ini, because the console cannot write a
 * systemd drop-in without root. An empty address is left out, so the
 * station's own RADIO_ADDR stands; a value that would not survive systemd's
 * parser is refused rather than written. */
class SounderEnvFile final
{
public:
    explicit SounderEnvFile(const QString &path);
    bool write(const QString &receiver, const QString &address) const;
    QString value(const QString &key) const;

private:
    QString m_path;
};

#endif
