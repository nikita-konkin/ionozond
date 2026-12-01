#include "sounderenvironment.h"

QProcessEnvironment sounderEnvironmentWithRadioAddress(
    QProcessEnvironment environment, const QString &radioAddress)
{
    if (!radioAddress.isEmpty())
        environment.insert(QLatin1String("RADIO_ADDR"), radioAddress);
    return environment;
}
