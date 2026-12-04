## ADDED Requirements

### Requirement: Console 显示场景加载和本体切换结果

Console SHALL 在场景加载请求进行期间显示目标并禁用加载按钮，根据当前 Episode 状态显示实际运行本体，并在独立的区域保留加载失败原因。

#### Scenario: 正在切换本体

- **WHEN** 操作员确认将场景加载为另一种本体，且请求仍在处理
- **THEN** 界面显示正在切换及目标本体，加载按钮不可用，重复触发不提交另一个加载请求

#### Scenario: 加载成功

- **WHEN** 加载成功且 Console 收到新 Episode 的状态
- **THEN** 场景工具栏显示实际运行的本体，加载按钮恢复可用

#### Scenario: 加载失败后继续轮询

- **WHEN** 加载请求失败，Console 随后继续正常刷新
- **THEN** 加载按钮恢复可用，错误原因持续可见，当前本体继续根据实际 Episode 显示
- **AND** 下一次确认加载时清除旧原因，取消确认保留现有提示
