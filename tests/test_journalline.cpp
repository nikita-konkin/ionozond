#include "../src/journalline.h"

#include <cstdio>

static bool check(bool ok, const char *message)
{
    if (!ok) std::printf("FAIL: %s\n", message);
    return ok;
}

static QDateTime opened()
{
    return QDateTime(QDate(2026, 12, 2), QTime(7, 41, 13), Qt::UTC);
}

static bool aStringMessageIsRead()
{
    return check(JournalLine(QByteArray(
                     "{\"__CURSOR\":\"s=9f;i=16b91\",\"__REALTIME_TIMESTAMP\":\"1796197331000000\","
                     "\"MESSAGE\":\"STATUS cyprus1 capturing 0.41 3\"}")).message()
                     == QLatin1String("STATUS cyprus1 capturing 0.41 3"),
                 "String message was not read");
}

static bool aByteArrayMessageIsDecoded()
{
    return check(JournalLine(QByteArray(
                     "{\"__CURSOR\":\"s=9f;i=16b92\",\"__REALTIME_TIMESTAMP\":\"1796197331000000\","
                     "\"MESSAGE\":[208,151,208,190,208,189,208,180,27]}")).message()
                     == QString::fromUtf8("Зонд\x1b"),
                 "Byte array message was not decoded");
}

static bool theCursorIsRead()
{
    return check(JournalLine(QByteArray(
                     "{\"__CURSOR\":\"s=a68;i=16b90;b=b64;m=11d8;t=6609;x=88c6\","
                     "\"__REALTIME_TIMESTAMP\":\"1796197331000000\",\"MESSAGE\":\"GPS locked\"}")).cursor()
                     == QLatin1String("s=a68;i=16b90;b=b64;m=11d8;t=6609;x=88c6"),
                 "Cursor was not read");
}

static bool anEntryWrittenBeforeOpeningIsReplayed()
{
    return check(JournalLine(QByteArray(
                     "{\"__CURSOR\":\"s=1\",\"__REALTIME_TIMESTAMP\":\"1796110800000000\","
                     "\"MESSAGE\":\"STATUS cyprus1 failed 9 0\"}")).replayed(opened()),
                 "Entry written before opening was not replayed");
}

static bool anEntryWrittenAfterOpeningIsNotReplayed()
{
    return check(!JournalLine(QByteArray(
                     "{\"__CURSOR\":\"s=2\",\"__REALTIME_TIMESTAMP\":\"1796197273500000\","
                     "\"MESSAGE\":\"STATUS cyprus1 writing\"}")).replayed(opened()),
                 "Entry written after opening was replayed");
}

static bool anEntryWithoutTimestampIsReplayed()
{
    return check(JournalLine(QByteArray("{\"__CURSOR\":\"s=3\",\"MESSAGE\":\"GPS locked\"}"))
                     .replayed(opened()),
                 "Entry without timestamp was not replayed");
}

static bool brokenJsonHasNoMessage()
{
    return check(JournalLine(QByteArray("{\"MESSAGE\":\"STATUS cyp")).message().isEmpty(),
                 "Broken JSON had a message");
}

int main()
{
    const bool results[] = {
        aStringMessageIsRead(),
        aByteArrayMessageIsDecoded(),
        theCursorIsRead(),
        anEntryWrittenBeforeOpeningIsReplayed(),
        anEntryWrittenAfterOpeningIsNotReplayed(),
        anEntryWithoutTimestampIsReplayed(),
        brokenJsonHasNoMessage(),
    };
    for (bool ok : results)
        if (!ok)
            return 1;
    std::printf("test_journalline: all passed\n");
    return 0;
}
