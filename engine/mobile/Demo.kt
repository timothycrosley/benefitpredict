import uniffi.benefitpredict_mobile.executeJson

fun main() {
    // Golden smoke tests distinguish a free result from a malformed request.
    val zero = executeJson("""{"schema_version":1,"operation":"annual_total","input":{"monthly_cents":0,"months":1,"care_cents":0}}""")
    check(zero.contains("\"total_cents\":0"))
    check(executeJson("{}").contains("\"error\":"))
    generateSequence(::readLine).forEach { println(executeJson(it)) }
}
