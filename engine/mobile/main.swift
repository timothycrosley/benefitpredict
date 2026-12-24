import Foundation

let zero = executeJson(request: #"{"schema_version":1,"operation":"annual_total","input":{"monthly_cents":0,"months":1,"care_cents":0}}"#)
precondition(zero.contains("\"total_cents\":0"))
precondition(executeJson(request: "{}").contains("\"error\":"))
while let line = readLine() {
    print(executeJson(request: line))
}
