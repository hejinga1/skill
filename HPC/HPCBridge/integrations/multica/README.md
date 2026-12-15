# Multica / 其它 Agent

优先使用标准stdio MCP或JSON CLI。个人部署可使用“登录地址+账号”引导，密码只在用户本机终端输入；通过网络共享时必须另行认证和授权，不把local stdio身份当所有用户的身份。

由于本工程没有获得Multica真实认证、工具分发和消息协议，未编造API地址或签名。接入方实现ChannelAdapter接口，传递经过认证的Context及安全transport/human approval/job grants，再将标准信封转换为目标渠道展示。

共享首次接入还需宿主提供 `profile_store`（按principal保存非敏感profile）和可选 `discovery_provider`；传入 `API(..., profile_store=..., discovery_provider=...)`。缺适配器时 onboarding/configure_profile 返回 identity_provider_required，不回退共享SSH账户；宿主负责自己的密码/SSO凭据，HPCBridge不接收密码。

未知接口/认证未实现时保持shared-mode拒绝，不以自报user_id、用户名或共享SSH账户临时绕过。
