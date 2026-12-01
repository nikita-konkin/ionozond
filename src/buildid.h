#ifndef BUILDID_H
#define BUILDID_H

#include <QString>

/** The line tools/build-native.sh writes beside the console binary, read as
 * the commit and branch the running console was built from, so the panel
 * shows which code a station is running. */
class BuildId final
{
public:
    explicit BuildId(const QString &path);
    QString text() const;

private:
    QString m_path;
};

#endif
