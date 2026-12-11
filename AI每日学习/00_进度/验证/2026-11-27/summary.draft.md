【草稿待主验收，未发送】11-27 · Android × AI 第12讲
主题：端云对账UI的显式查询意图：展示快照如何交回服务层门禁（续）
① enabled只是快照展示；执行前重新核查当前身份、scope、在途与预算。
② 完整身份意图交回服务层；原持久扣减COMMIT后才查询，放行不等于结束。
③ 同进程重投/同步重入已测；重启去重失效，不承诺跨进程exactly-once。
动态：Google ABFS接收缓存前核验当前依赖（11-17发布，今日首次收录）。
https://developers.googleblog.com/accelerating-development-for-massive-git-repositories/
动手：给拒绝结果加needs_refresh，只刷新快照、不自动查询。
Host 114行实现、12项测试通过；真实查询/模型/Android/真实并发未执行。
