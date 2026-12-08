#include "common.h"
#include "frmmain.h"

#include <QApplication>
#include <QDir>
#include <QDebug>

int main(int argc, char *argv[])
{
    QApplication a(argc, argv);
    a.setOrganizationName(QLatin1String("volgatech"));
    a.setApplicationName(QLatin1String("dsChirp"));

    QString error;
    const QString name = SounderInstance::selectName(a.arguments(), qEnvironmentVariable("IONOZOND_INSTANCE"), error);
    if (!error.isEmpty()) {
        qCritical().noquote() << error;
        return 2;
    }
    const SounderInstance instance(name, QDir::homePath());
    if (!instance.initializeSettings() && instance.isNamed()) {
        qCritical().noquote() << QStringLiteral("Cannot initialize console settings at %1").arg(instance.configIniPath());
        return 1;
    }
    qInstallMessageHandler(myMessageHandler);

    frmMain w(instance);
    w.show();
    return a.exec();
}
