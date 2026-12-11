# wecom-media-upload

- folder: `workbuddy-builtin`
- description (143 chars):

通过 A2ASendMessage 给企业微信聊天 Agent 发送本地文件（文件/图片/语音/视频）前，必须先用本 Skill 上传到企业微信 third_aibot 媒体库，再把上传返回的 media_url 放进 attachments，作为独立的文件 part 与文本一起发送。
