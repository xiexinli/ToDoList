# 2026-11-27 来源实读证据

## S01 Google：加速超大Git仓库开发（ABFS）
- URL：https://developers.googleblog.com/accelerating-development-for-massive-git-repositories/
- HTTP200，curl退出0；BODY_READ；观察时间：2026-11-27T08:05:45.160730+08:00
- 发布：2026-11-17；更新：待核实
- 定位：正文Solution: ABFS / Correct two-phase build caching
> Before accepting and applying a candidate result, ABFS verifies the candidate’s recorded read patch against the current CASFS state. If even a hidden dependency has a different hash on disk, ABFS rejects the stale candidate and reruns the step with tapping enabled.

## S02 腾讯智能体套件全栈开发工程师详情API
- URL：https://careers.tencent.com/tencentcareer/api/post/ByPostId?postId=2074756587444158464
- HTTP200，curl退出0；BODY_READ；观察时间：2026-11-27T08:05:45.160730+08:00
- 发布：待核实；更新：2026年11月09日
- 定位：JSON Data.RecruitPostName / Responsibility / Requirement / LastUpdateTime
> 1.计算机相关专业本科及以上学历，3 年以上全栈开发经验，主导过复杂系统的全生命周期研发；
2.精通至少两种技术栈组合，例如 TypeScript+Node.js / Python / Java / Go + React，有桌面客户端（Electron 等）或跨平台开发经验者优先；
3.熟悉分布式系统设计，掌握微服务、容器化、CI/CD 等工程实践，有高并发、多租户或私有化交付场景的优化经验者优先；
4.具备出色的技术方案规划能力，能输出符合 Clean Architecture / Domain-Driven Design 原则的设计文档；
5.有 Agent 开发经验，熟悉 Agent 架构设计、Prompt 工程、RAG 应用、大模型推理服务化等 AI 工程化流程，具备智能体编排与工具链集成能力者优先；
6.有 To B 产品、企业级 SaaS / 私有化部署、VPC / 专有云交付相关经验者优先；
7.有沙箱隔离与 Agent Runtime 相关架构经验，有容器沙箱、安全隔离执行环境、Runtime 生命周期管理等实践经验者优先；
8.善用AI 提升生产力， 能高效驾驭AI Coding编程范式(把 AI 当作可委派的执行单元,而非补全工具), 在 spec / context / harness 层面有方法论；
9.强烈的 owner 意识，具备优秀的跨团队协同能力，主导过 5 人以上研发团队协作经验优先。

## S03 腾讯智能体套件全栈开发岗位页面
- URL：https://careers.tencent.com/jobdesc.html?postId=2074756587444158464
- HTTP200，curl退出0；SHELL；观察时间：2026-11-27T08:05:45.160730+08:00
- 发布：待核实；更新：待核实
- 定位：HTML title与空页面正文
> 岗位详情 | 腾讯招聘；职责要求未在HTML正文取得，不据此判断可投递。

## S04 Android UI events架构文档
- URL：https://developer.android.com/topic/architecture/ui-layer/events
- HTTP200，curl退出0；BODY_READ；观察时间：2026-11-27T08:05:45.160730+08:00
- 发布：待核实；更新：2026-05-18 UTC
- 定位：正文Handle user events / User events in lazy lists / Other use cases / 页脚
> If the event requires performing business logic, such as refreshing the data on the screen, it should be processed by the ViewModel. Instead, expose the event as a lambda function parameter in the composable. Having multiple concurrent consumers results in the delivered exactly once contract becoming extremely difficult to guarantee.