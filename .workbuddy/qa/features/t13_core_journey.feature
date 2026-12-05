Feature: T6-⑨ 字数门禁与质检任务包核心旅程
  作为网文作者
  我希望流水线按章卡预算拦截字数不足，并把含剧透任务包隔离
  以便质检结论可信且写正文上下文不被剧透污染

  Scenario: 无章卡项目不被字数门禁误伤
    Given 临时项目无章卡（正文与台账均复制到临时项目）
    When 运行本章流水线
    Then 退出码为 2 且报告含 9 发现
    And stdout 提示字数门禁未启用

  Scenario: 章卡字数不足必须拦截
    Given 临时项目章卡预算 1000
    When 运行本章流水线
    Then 退出码为 2 且报告含字数不足

  Scenario: 有章卡但缺本章预算必须 fail-closed
    Given 临时项目章卡缺本章预算
    When 运行本章流水线
    Then 退出码为 2 且报告含检测不完整

  Scenario: 章卡放在项目根也必须生效
    Given 临时项目章卡在根目录且预算 1000
    When 运行本章流水线
    Then 退出码为 2 且报告含字数不足

  Scenario: 评测任务包 CLI 写入隔离目录
    Given 临时输出目录
    When 运行 run_eval task 模式
    Then 任务包落在质检任务子目录且顶层无任务包
