#ifndef SOUNDERENVIRONMENT_H
#define SOUNDERENVIRONMENT_H

#include <QProcessEnvironment>
#include <QString>

QProcessEnvironment sounderEnvironmentWithRadioAddress(
    QProcessEnvironment environment, const QString &radioAddress);

#endif
