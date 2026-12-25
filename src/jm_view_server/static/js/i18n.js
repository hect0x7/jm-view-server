/* ============================================================
   jm-view-server · 轻量中英双语引擎（默认中文零开销，切英文全面翻译）
   语言偏好存于 localStorage['jmv-lang'] ('zh' | 'en')，并同步写入 Cookie jmv_lang。
   ============================================================ */
(function () {
  'use strict';

  var STORAGE_KEY = 'jmv-lang';
  var COOKIE_KEY = 'jmv_lang';
  var CJK_RE = /[\u4e00-\u9fff]/;
  var TRANSLATABLE_ATTRS = ['placeholder', 'title', 'aria-label', 'data-tip'];
  var SKIP_TAGS = {
    SCRIPT: 1,
    STYLE: 1,
    CODE: 1,
    PRE: 1,
    TEXTAREA: 1,
    SVG: 1,
    NOSCRIPT: 1,
    KBD: 1
  };

  /* 严格跳过用户内容与禁止翻译区：书名、文件名、路径段、作者/标签、聊天正文、更新日志正文等 */
  var SKIP_SELECTOR = [
    '.no-i18n',
    '[data-no-i18n]',
    '.file-name',
    '.file-link',
    '.jm-formal-title',
    '.card-name-link',
    '.item-title',
    '.path-text',
    '.breadcrumb-item',
    '.column-item-name',
    '.finder-column-title',
    '.column-meta-strip-title',
    '.archive-crumbs-trail',
    '.archive-crumb-cur',
    '.archive-crumb-btn',
    '.archive-status-name',
    '#crumbsView a',
    '#crumbsView .cur',
    '.meta-chip',
    '.meta-chip-author',
    '.meta-chip-tag',
    '.meta-chip-more',
    '.meta-id-text',
    '.dir-meta-title',
    '.dir-meta-desc',
    '.dir-meta-author',
    '.dir-meta-tag',
    '.reader-title',
    '.reader-archive-unlock-name',
    '.reader-meta-name',
    '.reader-meta-title',
    '.reader-meta-desc',
    '.reader-meta-author',
    '.reader-meta-tag',
    '.reader-meta-pill.is-author',
    '.reader-meta-pill.is-tag',
    '.favorite-caption h3',
    '.favorite-source',
    '.favorite-dir-name',
    '.favorite-dir-path',
    '.bm-name',
    '.bm-path',
    '.recent-item-name',
    '.recent-item-path',
    '.mobile-recent-list',
    '.message-bubble',
    '.message-sender',
    '.message-ip-badge',
    '.rank-name',
    '.about-changelog-body',
    '.about-path',
    '.about-link-url',
    '.about-feed-url',
    '.about-opds-url',
    '#uploadTarget',
    '.target-path',
    '.upload-item-name',
    '.file-queue-name',
    '.cut-item-title',
    '.cut-title',
    '.blindbox-book-title',
    '.radio-book-title'
  ].join(',');

  /* ---------- 精确中文 → 英文词典 ---------- */
  var DICT = {
    /* 导航与通用 */
    '浏览': 'Browse',
    '文件浏览': 'Files',
    '文件浏览器 | 离线看本': 'File Browser | Offline Reader',
    '文件浏览器 V2 | 离线看本': 'File Browser V2 | Offline Reader',
    '本地看本': 'Local Reader',
    '收藏': 'Favorites',
    '收藏 · 看本': 'Favorites · Reader',
    '收藏夹': 'Bookmarks',
    '我的收藏': 'My Favorites',
    '消息': 'Messages',
    '局域网消息': 'LAN Chat',
    '局域网消息 · JM Server': 'LAN Chat · JM Server',
    '消息中心': 'Message Center',
    '上传文件': 'Upload',
    '上传文件 · jm-view-server': 'Upload · jm-view-server',
    '设置': 'Settings',
    '设置 · jm-view-server': 'Settings · jm-view-server',
    '登录': 'Sign In',
    '登录 · jm-view-server': 'Sign In · jm-view-server',
    '退出': 'Exit',
    '退出登录': 'Sign Out',
    '深色模式': 'Dark Mode',
    '浅色模式': 'Light Mode',
    '切换深色模式': 'Toggle Dark Mode',
    '切换浅色模式': 'Switch to Light Mode',
    '切换到深色模式': 'Switch to Dark Mode',
    '切换到浅色模式': 'Switch to Light Mode',
    '切换深浅色模式': 'Toggle Light/Dark Mode',
    '抽盲盒': 'Blind Box',
    '随机浏览': 'Shuffle Browse',
    '导演剪辑版': "Director's Cut",
    '导演剪辑版 · 看本': "Director's Cut · Reader",
    '确认': 'Confirm',
    '确定': 'OK',
    '取消': 'Cancel',
    '保存': 'Save',
    '保存设置': 'Save Settings',
    '保存修改': 'Save Changes',
    '保存名称': 'Save Name',
    '复制': 'Copy',
    '已复制': 'Copied',
    '复制地址': 'Copy URL',
    '复制链接': 'Copy Link',
    '复制命令': 'Copy Command',
    '复制内容': 'Copy Content',
    '复制访问地址': 'Copy Access URL',
    '关闭': 'Close',
    '关闭通知': 'Dismiss notification',
    '删除': 'Delete',
    '移除': 'Remove',
    '重命名': 'Rename',
    '移动': 'Move',
    '移动到…': 'Move to...',
    '移动到其它目录': 'Move to Another Folder',
    '新建': 'New',
    '创建': 'Create',
    '新建文件夹': 'New Folder',
    '在当前目录新建文件夹': 'Create a new folder here',
    '返回': 'Back',
    '返回上级': 'Parent Folder',
    '返回上一层': 'Parent Folder',
    '返回上一页': 'Go Back',
    '上一层': 'Up One Level',
    '上级目录': 'Parent Folder',
    '回到首页': 'Back to Home',
    '回到共享目录': 'Back to Shared Folder',
    '根目录': 'Root Folder',
    '搜索': 'Search',
    '筛选': 'Filter',
    '排序': 'Sort',
    '排序方式': 'Sort By',
    '刷新': 'Refresh',
    '重试': 'Retry',
    '重新加载': 'Reload',
    '撤销': 'Undo',
    '恢复': 'Reset',
    '恢复默认': 'Reset Default',
    '全部': 'All',
    '清空': 'Clear',
    '清除筛选': 'Clear Filter',
    '清空过滤': 'Clear Filter',
    '更多操作': 'More Actions',
    '更多文件操作': 'More File Actions',
    '更多操作与位置': 'More Actions & Location',
    '文件与收藏操作': 'File & Favorite Actions',
    '文件操作与图片收藏': 'File Actions & Favorite Images',
    '常用操作': 'Common Actions',
    '常用功能': 'Quick Tools',
    '快捷方式': 'Shortcuts',
    '位置与导航': 'Location & Navigation',
    '外观与连接': 'Appearance & Connection',
    '目录导航': 'Folder Navigation',
    '收起侧栏': 'Collapse Sidebar',
    '展开侧栏': 'Expand Sidebar',
    '拖拽调整宽度，拖到最窄自动折叠': 'Drag to resize; drag to narrowest to collapse',
    '展开全部': 'Expand All',
    '收起': 'Collapse',
    '全选': 'Select All',
    '取消全选': 'Deselect All',
    '处理中…': 'Processing...',
    '加载中...': 'Loading...',
    '请稍候…': 'Please wait...',
    '打开': 'Open',
    '查看': 'View',
    '下载': 'Download',
    '下载文件': 'Download File',
    '下载原文件': 'Download Original',
    '下载原包': 'Download Archive',
    '打包下载': 'Download ZIP',
    '移入回收站': 'Move to Trash',
    '批量移入回收站': 'Move Selected to Trash',
    '确认移入回收站': 'Confirm Move to Trash',
    '可在服务器电脑的回收站中恢复': 'Can be restored from the server recycle bin',
    '在文件管理器中显示': 'Reveal in File Manager',
    '已在系统文件管理器中打开': 'Opened in system file manager',
    '无法打开该位置': 'Unable to open this location',
    '打开失败，请重试': 'Failed to open, please retry',
    '操作失败，请重试': 'Operation failed, please retry',
    '服务器地址已复制': 'Server address copied',
    '访问地址已复制': 'Access URL copied',
    '链接已复制': 'Link copied',
    '或': 'or',
    '未知': 'Unknown',
    '未知错误': 'Unknown error',
    '输入内容': 'Enter value',

    /* 登录与错误页 */
    '你的本地': 'Your Local',
    '离线看本空间': 'Offline Comic Space',
    '把本地文件夹变成清爽的漫画阅读页，电脑下载、手机躺看，同一局域网即刻共享。': 'Turn local folders into a clean comic reader. Download on PC, read on phone, and share instantly over LAN.',
    '纯本地运行，数据不出内网': 'Runs locally; your data stays on your network',
    '密码 + IP 白名单双重保护': 'Protected by password + IP allowlist',
    'PC / 手机自适应，一处部署多端访问': 'Responsive for PC & mobile; deploy once, read anywhere',
    '欢迎回来': 'Welcome Back',
    '输入访问密码以进入你的看本空间': 'Enter the access password to continue',
    '访问密码': 'Access Password',
    '请输入密码': 'Enter password',
    '显示密码': 'Show password',
    '隐藏密码': 'Hide password',
    '进入': 'Sign In',
    '验证中…': 'Signing in...',
    '密码错误': 'Incorrect password',
    '密码错误，请重试': 'Incorrect password, please retry',
    '登录已失效，请重新登录': 'Session expired, please sign in again',
    '登录已失效，请刷新页面重新登录': 'Session expired, please refresh and sign in again',
    '请先登录': 'Please sign in first',
    '去登录': 'Sign In',
    '路径不存在 · jm-view-server': 'Path Not Found · jm-view-server',
    '路径不可用': 'Path Unavailable',
    '路径不存在或已被移除': 'Path does not exist or has been removed',
    '你访问的位置': 'The path you requested',
    '可能已被删除、重命名，或链接已失效。': 'may have been deleted, renamed, or the link has expired.',
    '返回文件浏览': 'Back to Files',

    /* 文件列表与压缩包 */
    '看本': 'Read',
    '看图': 'View',
    '开始看本': 'Start Reading',
    '开始阅读': 'Start Reading',
    '压缩包': 'Archive',
    '只读压缩包': 'Read-only Archive',
    '只读压缩包状态': 'Read-only archive status',
    '压缩包内部为只读视图': 'Archive contents are read-only',
    '压缩包路径导航': 'Archive path navigation',
    '压缩包已加密': 'Encrypted Archive',
    '压缩包已加密，请输入密码解锁': 'Archive is encrypted, enter password to unlock',
    '加密压缩包': 'Encrypted Archive',
    '加密压缩包解锁': 'Unlock Encrypted Archive',
    '解锁加密压缩包': 'Unlock Encrypted Archive',
    '已加密，点击解锁': 'Encrypted, click to unlock',
    '加密': 'Locked',
    '已解锁': 'Unlocked',
    '输入密码': 'Enter Password',
    '解压密码': 'Archive Password',
    '请输入解压密码': 'Enter archive password',
    '请输入压缩包密码': 'Enter archive password',
    '记住密码': 'Remember password',
    '记住密码（服务端安全保存，下次免输）': 'Remember password (saved securely on server)',
    '记住密码（下次打开自动解锁）': 'Remember password (auto-unlock next time)',
    '解锁': 'Unlock',
    '解锁并打开': 'Unlock & Open',
    '解锁并阅读': 'Unlock & Read',
    '解锁中...': 'Unlocking...',
    '忘记密码': 'Forget Password',
    '清除该压缩包的记忆密码': 'Forget saved password for this archive',
    '已清除该压缩包的记忆密码': 'Saved archive password cleared',
    '清除密码失败': 'Failed to clear password',
    '隐藏信息': 'Hide Info',
    '显示信息': 'Show Info',
    '文件名': 'Name',
    '类型': 'Type',
    '大小': 'Size',
    '修改日期': 'Modified',
    '操作': 'Actions',
    '预览': 'Preview',
    '调整文件名与类型列宽': 'Resize name and type columns',
    '调整类型与大小列宽': 'Resize type and size columns',
    '名称 ↑': 'Name ↑',
    '名称 ↓': 'Name ↓',
    '类型 ↑': 'Type ↑',
    '类型 ↓': 'Type ↓',
    '日期 ↑': 'Date ↑',
    '日期 ↓': 'Date ↓',
    '大小 ↑': 'Size ↑',
    '大小 ↓': 'Size ↓',
    '漫画': 'Comic',
    '连载': 'Series',
    '连载合集': 'Series',
    '本地图集': 'Gallery',
    '已加密': 'Encrypted',
    '已保存密码': 'Saved Password',
    '未统计': 'Not calculated',
    '目标失效': 'Broken Link',
    '图片': 'Image',
    '视频': 'Video',
    '元数据': 'Metadata',
    '文件': 'File',
    '加密 ZIP': 'Locked ZIP',
    '加密 CBZ': 'Locked CBZ',
    '失效链接': 'Broken Link',
    '列表视图': 'List View',
    '网格视图': 'Grid View',
    '分栏视图': 'Column View',
    '文件分栏浏览': 'Column Browser',
    '切换视图': 'Switch View',
    '列表': 'List',
    '网格': 'Grid',
    '分栏': 'Column',
    '行按钮': 'Row Actions',
    '分栏显示行按钮': 'Show Row Actions in Columns',
    '在分栏每行显示快捷操作按钮': 'Show quick action buttons on each column row',
    '文件夹': 'Folder',
    '进入文件夹': 'Open Folder',
    '当前目录': 'Current Folder',
    '上传到当前目录': 'Upload Here',
    '多选批量操作': 'Batch Select',
    '退出多选': 'Exit Selection',
    '已选 0 项': '0 selected',
    '驱动器': 'Drives',
    '切换驱动器': 'Switch Drive',
    '最近浏览': 'Recent',
    '还没有浏览记录': 'No recent folders yet',
    '收藏目录': 'Bookmarked Folders',
    '关闭收藏目录': 'Close Bookmarks',
    '收藏当前目录': 'Bookmark Current Folder',
    '当前目录已收藏': 'Current folder bookmarked',
    '当前目录已在收藏目录中': 'Folder is already bookmarked',
    '已收藏': 'Bookmarked',
    '已添加到收藏目录': 'Added to bookmarked folders',
    '已移除收藏目录': 'Removed from bookmarked folders',
    '已恢复收藏目录': 'Restored bookmarked folder',
    '移除收藏目录': 'Remove Bookmarked Folder',
    '还没有收藏任何文件夹': 'No bookmarked folders yet',
    '暂无收藏': 'No bookmarks yet',
    '图片收藏': 'Favorite Images',
    '收藏图片': 'Favorite Images',
    '导出收藏图': 'Export Favorites',
    '没有匹配的文件或文件夹': 'No matching files or folders',
    '当前目录没有文件或文件夹': 'This folder is empty',
    '目录加载失败': 'Failed to load folder',
    '正在加载目录内容': 'Loading folder contents...',
    '点击可手动输入路径跳转': 'Click to enter a path directly',
    '输入绝对路径，按回车跳转...': 'Enter absolute path and press Enter...',
    '搜索名称，支持 作者: / 标签: / 编号:': 'Search name, supports author: / tag: / id:',
    '搜索漫画…': 'Search comics...',
    '按作者或标签筛选': 'Filter by author or tag',
    '目标': 'Target',
    '目标失效': 'Broken Link',
    '回到顶部': 'Back to Top',
    '补全': 'Fetch',
    '补全信息': 'Fetch Info',
    '补全漫画信息': 'Fetch Comic Info',
    '更新漫画信息': 'Update Comic Info',
    '补全 / 更新漫画信息': 'Fetch / Update Comic Info',
    '批量补全漫画信息': 'Batch Fetch Comic Info',
    '扫描当前目录及子目录并批量补全漫画信息': 'Scan current and subfolders to fetch comic metadata',
    '自动扫描当前目录及子目录中带 JM 编号但缺少信息的漫画文件夹': 'Automatically scan folders with JM IDs missing metadata',
    '当前目录漫画信息': 'Current Folder Comic Info',
    '当前目录漫画摘要': 'Current Folder Comic Summary',
    '查看元数据': 'View Metadata',
    '元数据文件': 'Metadata File',
    '关闭元数据预览': 'Close Metadata Preview',
    '已复制元数据内容': 'Metadata copied',
    '正在加载元数据内容…': 'Loading metadata...',
    '正在获取漫画信息…': 'Fetching comic info...',
    '正在在线获取并保存漫画信息，请稍候…': 'Fetching and saving comic info, please wait...',
    '正在扫描目录…': 'Scanning folders...',
    '正在补全…': 'Fetching...',
    '开始补全': 'Start Fetching',
    '重试补全': 'Retry Fetch',
    '获取并保存': 'Fetch & Save',
    '获取中…': 'Fetching...',
    '重新获取': 'Refetch',
    '补全漫画信息失败': 'Failed to fetch comic info',
    '批量补全失败': 'Batch fetch failed',
    '扫描目录失败': 'Failed to scan folder',
    '无法完成目录扫描': 'Unable to complete folder scan',
    '读取元数据文件失败': 'Failed to read metadata file',
    '请输入 JM ID': 'Please enter a JM ID',
    '请输入有效的纯数字 JM ID': 'Please enter a valid numeric JM ID',
    'JM ID 应为纯数字（可带 JM 前缀）': 'JM ID must be digits (optional JM prefix)',
    '输入 JM ID（如 422866）': 'Enter JM ID (e.g. 422866)',
    '输入 JM 本子/章节纯数字 ID（例如 422866）': 'Enter numeric JM album/chapter ID (e.g. 422866)',
    '作者': 'Author',
    '标签': 'Tags',
    '编号': 'ID',
    '作品': 'Series',
    '角色': 'Characters',
    '观看': 'Views',
    '喜欢': 'Likes',
    '评论': 'Comments',
    '简介': 'Description',
    '发布': 'Published',
    '更新': 'Updated',
    '发布日期': 'Published',
    '更新日期': 'Updated',
    '当前章节': 'Current Chapter',
    '当前': 'Current',
    '未下载': 'Not Downloaded',
    '未命名漫画': 'Untitled Comic',
    '在书架筛选': 'Filter in Library',
    '禁漫原页 ↗': 'Source Page ↗',
    '打开禁漫原页 ↗': 'Open Source Page ↗',
    '当前目录还没有漫画信息': 'No comic metadata for this folder yet',
    '可输入 JM 编号在线获取并保存为 meta_jm.yml。': 'Enter a JM ID to fetch online and save as meta_jm.yml.',
    '将在当前目录中创建文件夹': 'Create a new folder in the current directory',
    '输入文件夹名称': 'Enter folder name',
    '文件夹名称不能为空': 'Folder name cannot be empty',
    '名称不能为空': 'Name cannot be empty',
    '名称中不能包含斜杠 / 或 \\': 'Name cannot contain / or \\',
    '请输入新的名称': 'Enter new name',
    '输入新名称': 'Enter new name',
    '正在创建…': 'Creating...',
    '正在重命名…': 'Renaming...',
    '正在移动…': 'Moving...',
    '正在移入回收站…': 'Moving to trash...',
    '正在开始打包下载…': 'Preparing ZIP download...',
    '已移入回收站': 'Moved to trash',
    '已移动到目标目录': 'Moved to destination',
    '移入回收站失败': 'Failed to move to trash',
    '移入回收站未全部完成': 'Some items could not be moved to trash',
    '将此项目移入回收站？': 'Move this item to trash?',
    '选中的文件和文件夹将移入服务器电脑的回收站。': 'Selected files and folders will be moved to the server recycle bin.',
    '当前目录没有可移入的子文件夹': 'No subfolders available to move into',
    '请先勾选项目': 'Please select items first',
    '请先勾选要打包的文件夹': 'Please select folders to download as ZIP',
    '打包下载仅支持文件夹，已跳过所选文件': 'ZIP download supports folders only; files were skipped',
    '已恢复默认列宽': 'Column widths reset to default',
    '已有项目正在处理，请稍候': 'Another operation is in progress, please wait',
    '正在处理上一项操作，请稍候': 'Processing previous operation, please wait',
    '服务器未确认操作成功，请刷新确认文件状态': 'Server did not confirm success; please refresh to verify',
    '服务器返回了无法识别的结果，请刷新确认文件状态': 'Unrecognized server response; please refresh to verify',
    '请求中断，请刷新确认文件状态': 'Request interrupted; please refresh to verify',
    '连接中断，请刷新确认文件状态': 'Connection lost; please refresh to verify',
    '网络请求失败，请稍后重试': 'Network request failed, please retry',
    '网络连接中断，请重试': 'Network connection lost, please retry',
    '请重试': 'Please retry',
    '调整文件名与大小列宽': 'Resize Name and Size columns',
    '调整大小与修改日期列宽': 'Resize Size and Modified columns',
    '调整修改日期与操作列宽': 'Resize Modified and Actions columns',
    '调整操作与预览列宽': 'Resize Actions and Preview columns',
    '文件导航': 'File Navigation',
    '请在左侧选择一个相册(本子)进行阅读': 'Select a comic folder on the left to read',
    '请在左侧选择一个相册(本子)进行阅读，或点击单个图片预览': 'Select a comic folder on the left to read, or click an image to preview',
    '以本子模式浏览当前目录': 'Read current folder in comic mode',
    '打开聊天室': 'Open LAN Chat',
    '查看收藏夹': 'View Bookmarks',
    '点击复制服务器地址': 'Click to copy server URL',
    '返回旧版': 'Classic View',
    '确认删除此收藏?': 'Remove this bookmark?',

    /* 阅读器 */
    '下拉': 'Scroll',
    '单页': 'Single',
    '双页': 'Double',
    '双页下拉': 'Double Scroll',
    '双页翻页': 'Double Page',
    '浏览方式': 'Browsing Style',
    '连续下拉': 'Continuous Scroll',
    '逐页翻页': 'Paged Spreads',
    '阅读方向': 'Reading Direction',
    '双页浏览方式': 'Double-Page Style',
    '连续下拉或逐页翻页': 'Continuous scroll or paged spreads',
    '连续下拉纵向排布对开页；逐页翻页单屏完整贴合视口。': 'Continuous scroll stacks spreads vertically; paged spreads fit one spread per screen.',
    '下拉阅读': 'Vertical Scroll',
    '单页阅读': 'Single Page',
    '双页阅读': 'Double Page',
    '阅读方式': 'Reading Mode',
    '阅读设置': 'Reader Settings',
    '面板与显示': 'Panels & Display',
    '快捷操作': 'Quick Actions',
    '从左到右': 'Left to Right',
    '从右到左': 'Right to Left',
    '从左向右': 'Left to Right',
    '从右向左': 'Right to Left',
    '从右向左 (日漫)': 'Right to Left (Manga)',
    '从右向左（日漫）': 'Right to Left (Manga)',
    '双页排版：从左向右': 'Double page: Left to Right',
    '双页排版：从右向左 (日漫)': 'Double page: Right to Left (Manga)',
    '左→右': 'L→R',
    '右←左': 'R←L',
    '阅读增强': 'Enhancements',
    '无缝条漫': 'Seamless Webtoon',
    '下拉模式 0px 零缝拼接': '0px gapless stitching in scroll mode',
    '自动切白边': 'Auto Trim Margins',
    '非破坏性实时裁切白/黑边': 'Non-destructive real-time white/black margin trim',
    '非破坏性实时裁切白边或黑边，不改动原图': 'Non-destructive real-time white/black margin trimming without altering originals',
    '预加载页数': 'Preload Pages',
    '提前缓存后续页面，翻页更流畅': 'Pre-cache upcoming pages for smoother turning',
    '自动': 'Auto',
    '自动适配': 'Auto Fit',
    '自定义宽度': 'Custom Width',
    '画面大小': 'Image Size',
    '图片宽度': 'Image Width',
    '图片适配': 'Image Fit',
    '双页排版方向': 'Double-Page Direction',
    '双页画面比例': 'Double-Page Width Scale',
    '翻页器与手柄': 'Pager & Gamepad',
    '外设控制': 'Peripheral Controls',
    '蓝牙翻页器': 'Bluetooth Pager',
    '映射翻页键 / 方向键整屏翻动': 'Map pager / arrow keys to full-page turns',
    '映射翻页键与方向键整屏翻动': 'Map pager & arrow keys to full-page turns',
    '反向翻页': 'Reverse Page Turn',
    '适配上下键映射相反的蓝牙翻页器': 'For Bluetooth pagers with inverted up/down keys',
    '反向翻页（适配反向翻页器）': 'Reverse Turn (for inverted pagers)',
    '支持即插即用游戏手柄：摇杆 / LB·RB 翻页 · LT / RT 缩放 · Y 切模式 · Start 工具栏': 'Plug & play gamepad: Stick / LB·RB turn · LT / RT zoom · Y mode · Start toolbar',
    '手柄未连接（接入即用）': 'No gamepad connected (plug & play)',
    '游戏手柄': 'Gamepad',
    '摇杆/LB·RB 翻页 · LT/RT 缩放 · Y 切模式 · Start 工具栏': 'Stick/LB·RB turn · LT/RT zoom · Y mode · Start toolbar',
    '智能校对': 'Smart Proof',
    '取消校对': 'Cancel Proof',
    '检查相邻图片，自动补空白页让跨页画面对齐，可撤销': 'Inspect adjacent pages and insert blank pages to align spreads (undoable)',
    '停止本次检查，不改动插页': 'Stop check without modifying blank pages',
    '插空白页': 'Insert Blank Page',
    '插入空白页': 'Insert Blank Page',
    '在此页前插入空白页': 'Insert Blank Page Before This Page',
    '移除空白页': 'Remove Blank Page',
    '移除此空白页': 'Remove Blank Page',
    '✕ 移除插页': '✕ Remove Blank',
    '空白页': 'Blank Page',
    '空白插页': 'Blank Page',
    '插页': 'Blank',
    '已插入空白页': 'Blank page inserted',
    '已移除空白页': 'Blank page removed',
    '收藏本图': 'Favorite Image',
    '取消收藏': 'Unfavorite',
    '♡ 收藏图片': '♡ Favorite Image',
    '♥ 取消收藏': '♥ Unfavorite',
    '图片已收藏': 'Added to Favorites',
    '已取消收藏': 'Removed from Favorites',
    '已恢复收藏': 'Restored to Favorites',
    '图片操作': 'Image Actions',
    '关闭图片操作': 'Close Image Actions',
    '操作目标图片预览': 'Target image preview',
    '旋转': 'Rotate',
    '旋转图片': 'Rotate Image',
    '画板': 'Overview',
    '缩略图': 'Thumbnails',
    '总览': 'Overview',
    '打开缩略图总览': 'Open Thumbnail Overview',
    '关闭缩略图总览': 'Close Thumbnail Overview',
    '漫画缩略图总览': 'Comic Thumbnail Overview',
    '漫画页面缩略图': 'Comic page thumbnails',
    '双页预览': 'Spread Preview',
    '切换缩略图双页对开排版预览': 'Toggle double-page spread preview',
    '整本倒序': 'Reverse Order',
    '反转整本页面排列顺序': 'Reverse page order of entire comic',
    '记住排序': 'Remember Order',
    '保留这本书的顺序和空白插页，关闭后仅本次阅读有效': 'Keep custom order & blank pages for this book; off means session-only',
    '排序和阅读方向': 'Order & Reading Direction',
    '更多操作，排序和阅读方向': 'More actions, order & reading direction',
    '点缩略图跳页，拖动调整顺序，悬停或触屏操作可插入空白页。更多操作中可以切换阅读方向、倒序或恢复默认。': 'Click a thumbnail to jump, drag to reorder, hover or tap to insert blank pages. Use More to toggle direction, reverse, or reset.',
    '全屏': 'Fullscreen',
    '全屏阅读': 'Fullscreen',
    '切换全屏': 'Toggle Fullscreen',
    '下一话': 'Next Chapter',
    '上一话': 'Prev Chapter',
    '自动连播': 'Auto Next',
    '自动连播下本': 'Auto-Play Next Comic',
    '自动连播下一本': 'Auto-Play Next Comic',
    '取消自动连播': 'Cancel Auto Next',
    '立即进入': 'Read Now',
    '正在加载下一本...': 'Loading next comic...',
    '载入下一本失败': 'Failed to load next comic',
    '加载下一本失败，网络错误': 'Failed to load next comic (network error)',
    '护眼模式': 'Eye Care',
    '护眼滤镜': 'Eye Care Filter',
    '护眼': 'Eye Care',
    '顶部栏': 'Top Bar',
    '顶部栏开关': 'Toggle Top Bar',
    '进度条': 'Progress Bar',
    '进度条开关': 'Toggle Progress Bar',
    '原路返回': 'Go Back',
    '漫画信息': 'Comic Info',
    '关闭漫画信息': 'Close Comic Info',
    '阅读工具栏': 'Reader Toolbar',
    '展开阅读工具栏': 'Expand Reader Toolbar',
    '固定阅读工具栏': 'Pin Reader Toolbar',
    '取消固定阅读工具栏': 'Unpin Reader Toolbar',
    '工具栏已固定展开': 'Toolbar pinned open',
    '工具栏已取消固定': 'Toolbar unpinned',
    '跳页': 'Jump',
    '跳至': 'Go to',
    '前往': 'Go',
    '跳转页码': 'Jump to Page',
    '点击跳转页码': 'Click to jump to page',
    '输入目标页码': 'Enter page number',
    '页码': 'Page',
    '页码列表': 'Page List',
    '顶部': 'Top',
    '底部': 'Bottom',
    '跳到最后': 'Jump to End',
    '加载全部': 'Load All',
    '全载': 'Load All',
    '全部图片加载完成': 'All images loaded',
    '搜原本': 'Find Source',
    '阅读快捷键': 'Reader Shortcuts',
    '快捷键帮助': 'Keyboard Shortcuts',
    '关闭快捷键帮助': 'Close Shortcuts Help',
    '关闭提示': 'Dismiss',
    '关闭校对提示': 'Dismiss Proof Notice',
    '恢复默认大小': 'Reset Default Size',
    '已恢复适应屏幕': 'Reset to fit screen',
    '双页下拉画面比例已恢复为 98%': 'Double-scroll width scale reset to 98%',
    '双页翻页画面比例已恢复为 100%': 'Double-page width scale reset to 100%',
    '已开启无缝条漫（下拉模式 0px 拼接）': 'Seamless webtoon enabled (0px scroll gap)',
    '已关闭无缝条漫': 'Seamless webtoon disabled',
    '已开启自动切白边（不改动原图）': 'Auto trim enabled (non-destructive)',
    '已关闭自动切白边': 'Auto trim disabled',
    '已开启蓝牙翻页器模式': 'Bluetooth pager mode enabled',
    '已关闭蓝牙翻页器模式': 'Bluetooth pager mode disabled',
    '翻页器方向：反向': 'Pager direction: Reversed',
    '翻页器方向：默认': 'Pager direction: Normal',
    '已开启连播下一本': 'Auto-play next enabled',
    '已关闭连播下一本': 'Auto-play next disabled',
    '已经是第一页': 'Already on the first page',
    '已经是最后一页': 'Already on the last page',
    '继续': 'Resume',
    '当前浏览器不支持全屏API': 'Fullscreen API not supported by this browser',
    '网络错误，请稍后重试': 'Network error, please retry',
    '正在保存…': 'Saving...',
    '正在读取收藏状态…': 'Checking favorite status...',
    '重试读取收藏状态': 'Retry favorite status',
    '收藏操作失败，请重试': 'Favorite action failed, please retry',
    '无法识别图片': 'Unrecognized image',
    '无法读取收藏状态': 'Failed to read favorite status',
    '这张图片已不在本册中': 'This image is no longer in this comic',
    '已开启顺序与插页记忆': 'Order & blank page memory enabled',
    '已关闭记忆（刷新后重置）': 'Memory disabled (resets on reload)',
    '已恢复原始顺序并清空插页': 'Restored original order and cleared blanks',
    '已恢复选集原有的顺序和插页': 'Restored original cut order and blanks',
    '已恢复先前的排序与插页': 'Restored previous order and blanks',
    '已调整页面顺序': 'Page order updated',
    '已调转页面顺序': 'Page order reversed',
    '当前已是原始顺序': 'Already in original order',
    '页面序列已更新，无法撤销旧的重置': 'Page sequence changed; cannot undo previous reset',
    '拖动页面调序': 'Drag to reorder page',
    '拖动空白插页调序': 'Drag to reorder blank page',
    '空白插页，按住可拖动调序': 'Blank page, hold and drag to reorder',
    '⋮⋮ 拖动': '⋮⋮ Drag',
    '双页对齐调整': 'Spread alignment',
    '对齐调整': 'Alignment',
    '双页留白': 'Spread Gap',
    '对开': 'Spread',
    '对开留白': 'Spread Blank',
    '封面': 'Cover',
    '封面留白': 'Cover Blank',
    '留白占位': 'Blank Spacer',
    '没发现需要拼在一起的跨页，顺序未变。': 'No misaligned spreads found; order unchanged.',
    '跨页已经对齐，未重复插页。': 'Spreads are already aligned.',
    '已取消校对，顺序未变。': 'Proofing cancelled; order unchanged.',
    '已撤销校对，原来的顺序和插页已保留。': 'Proofing undone; previous order restored.',
    '排版有变化，已停止校对。': 'Layout changed; proofing stopped.',
    '校对未完成，请重试。': 'Proofing incomplete, please retry.',
    '校对组件未加载，请刷新阅读页后重试。': 'Proof engine not loaded; refresh and retry.',
    '当前浏览器无法读取画面，仍可手动插页。': 'Cannot inspect pixels in this browser; you can still insert blanks manually.',
    '不同册的页面已交错，请单独打开要校对的一册。': 'Pages from different comics are interleaved; open a single comic to proof.',
    '连续多页无法读取，请检查连接和原图后重试。': 'Multiple consecutive pages unreadable; check connection and retry.',
    '单页模式：点击左右翻页，按方向键翻页，右键图片可收藏/旋转，按 ? 查看帮助': 'Single mode: click sides or arrow keys to turn, right-click image for actions, ? for help',
    '双页翻页：视口贴合单屏对开，方向键 / 滚轮 / 点击左右区 / 滑动即可翻页': 'Double-page mode: fits screen; use arrows, wheel, clicks, or swipe to turn',
    '· 点击重试': '· Click to retry',
    '· 自动重试中': '· Retrying automatically',
    '原图不存在（HTTP 404）': 'Image not found (HTTP 404)',
    '无权访问原图（HTTP 403）': 'Access denied (HTTP 403)',
    '图片传输暂无响应': 'Image transfer timed out',
    '图片接收不完整': 'Incomplete image download',
    '图片接收中断': 'Image download interrupted',
    '图片解码失败': 'Image decode failed',
    '图片解码超时': 'Image decode timed out',
    '图片连接失败': 'Image connection failed',
    '排序已在别处更新。当前调整留在本机，请刷新后再编辑。': 'Order was updated elsewhere. Local edits kept; refresh before editing again.',

    /* 快捷键说明 */
    '长按图片': 'Long-press image',
    '右键图片': 'Right-click image',
    '点击左右侧': 'Click left/right',
    '滚轮 / 滑动': 'Wheel / Swipe',
    '单页 / 下拉：上一页；双页：无操作': 'Single / Scroll: Prev page; Double: None',
    '单页 / 下拉：下一页；双页：无操作': 'Single / Scroll: Next page; Double: None',
    '单页 / 下拉：上一页；双页：上一组（日漫模式为下一组）': 'Single / Scroll: Prev page; Double: Prev spread (Next in RTL)',
    '单页 / 下拉：下一页；双页：下一组（日漫模式为上一组）': 'Single / Scroll: Next page; Double: Next spread (Prev in RTL)',
    '单页：向上滚至页首后上一页；下拉：上一页；双页：向上滚动': 'Single: Scroll up then prev; Scroll: Prev; Double: Scroll up',
    '单页：向下滚至页尾后下一页；下拉：下一页；双页：向下滚动': 'Single: Scroll down then next; Scroll: Next; Double: Scroll down',
    '单页 / 双页翻页：上一页/组；下拉：上一页；双页下拉：向上滚动': 'Single / Double Page: Prev; Scroll: Prev; Double Scroll: Scroll up',
    '单页 / 双页翻页：下一页/组；下拉：下一页；双页下拉：向下滚动': 'Single / Double Page: Next; Scroll: Next; Double Scroll: Scroll down',
    '单页 / 下拉：第一 / 最后一页；双页：页首 / 页尾': 'Single / Scroll: First / Last page; Double: Top / Bottom',
    '单页 / 双页翻页 / 下拉：第一 / 最后一页；双页下拉：页首 / 页尾': 'Single / Double Page / Scroll: First / Last; Double Scroll: Top / Bottom',
    '单页：翻页；双页下拉 / 双页翻页：按阅读方向切换上 / 下一组': 'Single: Turn page; Double: Prev/Next spread by reading direction',
    '双页翻页：直接切换上一对 / 下一对跨页': 'Double Page: Turn to prev / next spread',
    '打开缩略图画板（拖拽调序 / 插页管理）': 'Open thumbnail overview (reorder / blank pages)',
    '切换下拉 / 单页 / 双页': 'Cycle Scroll / Single / Double mode',
    '切换下拉 / 单页 / 双页下拉 / 双页翻页': 'Cycle Scroll / Single / Double Scroll / Double Page',
    '双页：切换从左向右(1 2) / 从右向左(2 1)': 'Double: Toggle LTR (1 2) / RTL (2 1)',
    '展开 / 固定阅读工具栏': 'Expand / Pin reader toolbar',
    '打开图片操作面板（收藏 / 旋转 / 双页插页）': 'Open image actions (favorite / rotate / blank page)',
    '打开漫画信息面板': 'Open comic info panel',
    '关闭当前浮层': 'Close active overlay',

    /* 设置页与新特性 */
    '界面语言': 'Language',
    '界面语言 / Language': 'Language / 界面语言',
    '语言 / Language': 'Language / 界面语言',
    '切换后立即生效，无需刷新页面。': 'Applies immediately without reloading the page.',
    '语言已切换为英文': 'Language switched to English',
    '语言已切换为中文': 'Language switched to Chinese',
    '设备设置 · 按需同步记忆': 'Device Settings · Optional Sync',
    '设置分类': 'Settings Sections',
    '外观': 'Appearance',
    '外观设置': 'Appearance Settings',
    '阅读': 'Reader',
    '消息身份': 'Chat Identity',
    '快捷键': 'Shortcuts',
    '本地数据': 'Local Data',
    '跨设备同步': 'Cross-Device Sync',
    '数据同步': 'Data Sync',
    '关于与更新': 'About & Updates',
    '偏好与同步': 'Preferences & Sync',
    '把常用习惯提前设好': 'Configure your defaults once',
    '默认作用于当前浏览器；开启跨设备同步后，服务器允许的记忆和设置会共享。除标注需刷新生效的项目外，其余修改会立即应用。': 'Applies to this browser by default. With sync enabled, server-allowed history and settings are shared. Changes apply immediately unless noted.',
    '主题色和背景会立即应用到当前页面。': 'Accent color and background apply immediately.',
    '颜色模式': 'Color Theme',
    '跟随系统': 'System',
    '浅色': 'Light',
    '深色': 'Dark',
    '主题色': 'Accent Color',
    '自定义': 'Custom',
    '自定义取色': 'Custom Color',
    '背景图': 'Background Image',
    '背景图片': 'Background Image',
    '选择图片': 'Choose Image',
    '上传背景图': 'Upload Background',
    '清除背景': 'Clear Background',
    '背景淡化': 'Background Dimming',
    '越高背景越淡、内容越清晰。': 'Higher value dims background for clearer text.',
    '已恢复默认主题色': 'Accent color reset to default',
    '主题色已恢复默认': 'Accent color reset to default',
    '主题色已更新': 'Accent color updated',
    '颜色模式已更新': 'Color theme updated',
    '背景图已更新': 'Background image updated',
    '背景图片已更新': 'Background image updated',
    '背景图片已清除': 'Background image cleared',
    '已清除背景图': 'Background image cleared',
    '背景图片上传失败': 'Failed to upload background image',
    '背景图片清除失败': 'Failed to clear background image',
    '清除背景图失败，请重试': 'Failed to clear background, please retry',
    '背景淡化已更新': 'Background dimming updated',
    '请选择图片文件': 'Please choose an image file',
    '上传失败：请选图片文件': 'Upload failed: choose an image file',
    '设置打开文件浏览时的目录、视图和布局。': 'Configure folder browsing, default view, and layout.',
    '默认视图': 'Default View',
    '默认文件视图': 'Default File View',
    '选择打开文件浏览时的布局': 'Choose default layout for the file browser',
    '恢复上次浏览位置': 'Restore Last Location',
    '在这个浏览器打开文件浏览时，回到上次的目录和滚动位置': 'Reopen the last visited folder and scroll position in this browser',
    '折叠侧栏': 'Collapse Sidebar',
    '电脑上点左上角图标收放侧栏，点项目名回到共享目录': 'Click the top-left icon on desktop to toggle sidebar; click title for root',
    '显示分栏操作入口': 'Show Column Row Actions',
    '在分栏条目旁显示更多操作按钮': 'Display quick action buttons beside column items',
    '移入回收站前确认': 'Confirm Before Trash',
    '开启后先确认；关闭时直接回收，可在服务器电脑上恢复': 'Ask before moving to trash; when off, items go directly to server recycle bin',
    '恢复布局尺寸': 'Reset Layout Sizes',
    '将拖动调整过的宽度恢复到默认值': 'Restore dragged widths back to default',
    '侧栏宽度': 'Sidebar Width',
    '恢复侧栏宽度': 'Reset Sidebar Width',
    '侧栏宽度已恢复': 'Sidebar width reset',
    '列表列宽': 'Column Widths',
    '恢复列表列宽': 'Reset Column Widths',
    '列表列宽已恢复': 'Column widths reset',
    '打开漫画前就确定默认阅读方式。': 'Set your default reading experience before opening a comic.',
    '默认阅读模式': 'Default Reading Mode',
    '连续纵向浏览': 'Continuous vertical scroll',
    '逐页沉浸阅读': 'Immersive single-page view',
    '连续双页排列': 'Continuous double-page spread',
    '下拉阅读设置': 'Vertical Scroll Settings',
    '单页阅读设置': 'Single Page Settings',
    '双页阅读设置': 'Double Page Settings',
    '自动适配在窄窗口铺满可用宽度，宽窗口居中显示，最大 800 px。自定义宽度受窗口宽度限制。': 'Auto fit fills narrow windows and centers up to 800 px on wide screens. Custom width is capped by viewport.',
    '自动适配同时适应窗口宽高；自定义宽度允许纵向滚动。': 'Auto fit scales to viewport width & height; custom width allows vertical scrolling.',
    '选择双页的阅读顺序。': 'Choose reading order for double-page spreads.',
    '默认 98%，100% 为满宽。': 'Default 98%; 100% fills full width.',
    '通用阅读设置': 'General Reader Settings',
    '阅读区使用暖色调': 'Apply a warm tint to the reading area',
    '显示顶部栏': 'Show Top Bar',
    '标题与页码信息': 'Title and page counter',
    '显示底部进度': 'Show Bottom Progress',
    '页码和跳转进度条': 'Page indicator and scrubber bar',
    '到末页后倒计时进入': 'Count down to next comic at the end',
    '进入局域网消息页时自动填入。': 'Auto-filled when opening LAN Chat.',
    '默认昵称': 'Default Nickname',
    '留空时使用页面默认昵称': 'Leave blank for default page nickname',
    '默认昵称已更新': 'Default nickname updated',
    '阅读页按': 'Press',
    '也能随时打开这份帮助。': 'anytime in the reader to open this help.',
    '最近访问保存在本机。收藏目录和阅读进度只有参与同步且服务器允许时才共享；图片收藏始终由服务器共享。': 'Recent folders stay local. Bookmarks and reading progress sync only when enabled and allowed by server; favorite images are always stored on server.',
    '最近目录': 'Recent Folders',
    '阅读进度': 'Reading Progress',
    '清空收藏': 'Clear Bookmarks',
    '清空记录': 'Clear Recent',
    '清空进度': 'Clear Progress',
    '重新查看新手引导': 'Replay Quick Guide',
    '恢复全部偏好默认值': 'Reset All Preferences',
    '恢复全部偏好默认值？': 'Reset all preferences to defaults?',
    '恢复全部偏好默认值？收藏、最近目录和阅读进度不会被删除。': 'Reset all preferences? Bookmarks, recent folders, and progress are kept.',
    '外观、文件浏览、阅读模式和图片大小将恢复为初始默认设置；收藏目录、最近目录和阅读进度不会被删除。': 'Appearance, browsing, reader mode, and sizing will reset. Bookmarks, recent folders, and reading progress will not be deleted.',
    '已恢复默认偏好，正在刷新…': 'Preferences reset, reloading...',
    '设置已更新': 'Settings updated',
    '图片宽度已更新': 'Image width updated',
    '双页画面比例已更新': 'Double-page scale updated',
    '分栏操作入口设置已即时生效': 'Column actions setting applied',
    '回收站确认设置已即时生效': 'Trash confirmation setting applied',
    '已保存，下次打开文件浏览时生效': 'Saved; takes effect next time you open Files',
    '已保存，刷新页面后生效': 'Saved; takes effect after reload',
    '本地数据已清理': 'Local data cleared',
    '本机记录已清理，共享修改正在同步': 'Local records cleared; syncing changes',
    '此操作会立即清理记录，且无法撤销。': 'This immediately clears records and cannot be undone.',
    '当前范围正在参与跨设备同步，确认后也会同步清除服务器上的共享记录。': 'This scope is synced; confirming also clears shared records on the server.',
    '全部收藏目录': 'All Bookmarked Folders',
    '全部漫画阅读进度': 'All Reading Progress',
    '最近目录和上次浏览位置': 'Recent Folders & Last Position',
    '确认清除': 'Confirm Clear',
    '确定清除': 'Clear',
    '清除': 'Clear',

    /* 跨设备同步 */
    '在手机与电脑间接着阅读。': 'Pick up reading seamlessly across phone and PC.',
    '当前设备': 'This Device',
    '仅控制当前浏览器。': 'Controls this browser only.',
    '正在连接': 'Connecting',
    '参与同步': 'Participate in Sync',
    '此浏览器参与同步': 'Enable sync for this browser',
    '使用服务器的同步范围': 'Uses the sync scopes configured on the server',
    '重新同步': 'Sync Now',
    '合并收藏目录': 'Merge Bookmarks',
    '关闭仅停止同步，不删除已有数据。图片收藏由服务器统一保存。': 'Turning off stops syncing without deleting existing data. Favorite images are always stored on the server.',
    '服务器规则': 'Server Policy',
    '所有设备共用此规则。': 'Shared across all connected devices.',
    '本机管理': 'Host Managed',
    '允许设备同步': 'Allow Device Sync',
    '服务器开启同步': 'Enable sync on server',
    '默认开启，可调整同步范围': 'Enabled by default; customize allowed scopes below',
    '同步范围': 'Sync Scopes',
    '保存后对所有设备生效。': 'Applies to all devices after saving.',
    '同步范围由服务器电脑设置。': 'Sync scopes are managed on the host computer.',
    '已参与': 'Active',
    '未参与': 'Paused',
    '已同步': 'Synced',
    '同步设置已保存': 'Sync settings saved',
    '保存失败，修改已保留，请重试': 'Save failed; changes kept, please retry',
    '有未保存的修改': 'Unsaved changes',
    '未选择范围': 'No scopes selected',
    '阅读记忆': 'Reading History',
    '阅读偏好': 'Reader Preferences',
    '收藏的目录和添加时间': 'Bookmarked folders and timestamps',
    '接着上次的位置继续阅读': 'Resume from last read page',
    '排序与插页': 'Order & Blanks',
    '记住的调序与空白插页': 'Saved page order and blank pages',
    '下拉、单页或双页': 'Scroll, Single, or Double mode',
    '阅读方向': 'Reading Direction',
    '双页从左向右或从右向左': 'LTR or RTL in double-page mode',
    '双页比例': 'Double-Page Scale',
    '双页画布的宽度百分比': 'Canvas width percentage in double-page mode',
    '护眼滤镜的开关': 'Eye care filter toggle',
    '阅读页顶部栏是否显示': 'Reader top bar visibility',
    '底部阅读进度是否显示': 'Bottom progress bar visibility',
    '是否自动连播下一本': 'Auto-advance to next comic',
    '此浏览器未参与同步': 'Sync paused on this browser',
    '等待服务器开启同步': 'Waiting for server to enable sync',
    '连接失败，可重试': 'Connection failed, click to retry',
    '待同步：连接失败，可重试': 'Pending sync: connection failed, retry',
    '有修改待同步，请重试': 'Pending changes to sync, please retry',
    '同步请求失败': 'Sync request failed',
    '其他设备已更新，已采用服务器数据': 'Updated from another device; server data applied',
    '其他设备已更新，已采用服务器数据，请检查后重新操作': 'Updated elsewhere; server data applied, please review',
    '待同步记录已满，请先重试': 'Sync queue full, please retry',
    '本机存储空间不足': 'Local storage is full',
    '配置已被其他窗口修改，请检查后重新保存': 'Settings changed in another tab; review and save again',
    '将当前浏览器的收藏目录加入共享收藏；不会覆盖已有记录。': 'Merge local bookmarks into shared bookmarks without overwriting existing entries.',
    '要将本机收藏目录、阅读记忆和允许同步的阅读设置加入服务器吗？已有共享记录不会被覆盖。': 'Merge local bookmarks, reading history, and allowed preferences to the server? Existing shared records will not be overwritten.',

    /* 关于、更新、OPDS、二维码与桌面服务管理 */
    '版本更新、手机扫码连接、OPDS 订阅与服务管理。': 'Updates, mobile QR connect, OPDS catalog, and server management.',
    '版本与更新': 'Version & Updates',
    '正在读取运行信息': 'Loading runtime info...',
    '未检查': 'Not Checked',
    '最新': 'Latest',
    '检查更新': 'Check for Updates',
    '自动检查更新': 'Auto Check Updates',
    '立即更新': 'Update Now',
    '开始更新': 'Start Update',
    '更新中': 'Updating',
    '检查中': 'Checking',
    '校验中': 'Verifying',
    '安装中': 'Installing',
    '完成': 'Done',
    '检查失败': 'Check Failed',
    '更新失败': 'Update Failed',
    '发现新版本': 'Update Available',
    '已是最新': 'Up to Date',
    '已是最新版本': 'Already up to date',
    '尚未检查更新': 'Not checked for updates yet',
    '尚未检查更新。': 'Not checked for updates yet.',
    '尚未检查更新（请在服务器本机检查）': 'Not checked yet (check on host machine)',
    '尚未检查更新（请在服务器本机检查）。': 'Not checked yet (check on host machine).',
    '正在检查…': 'Checking...',
    '正在更新…': 'Updating...',
    '正在连接更新源检查更新…': 'Contacting update feed...',
    '正在准备下载…': 'Preparing download...',
    '正在下载新版本': 'Downloading update',
    '正在校验安装包（SHA-256）…': 'Verifying installer (SHA-256)...',
    '校验通过，准备安装…': 'Verified, launching installer...',
    '正在安装新版本，服务会自动重启，页面短暂断开属于正常现象…': 'Installing update; server will restart briefly...',
    '已启动安装': 'Installer Launched',
    '请手动重启': 'Restart Manually',
    '等待超时': 'Timed Out',
    '更新进度': 'Update Progress',
    '版本信息': 'Version Info',
    'SHA-256 校验': 'SHA-256 Verified',
    '更新日志': 'Changelog',
    '更新内容': "What's New",
    '发布页面': 'Release Page',
    'PyPI 页面': 'PyPI Page',
    '安装包': 'Installer',
    '在新标签页打开': 'Open in new tab',
    '在新标签页下载': 'Download in new tab',
    '打开发布页面': 'Open release page',
    '下载安装包': 'Download installer',
    '复制发布页面链接': 'Copy release page URL',
    '复制安装包下载链接': 'Copy installer URL',
    '升级命令已复制': 'Upgrade command copied',
    '更新设置': 'Update Settings',
    '是否自动检查，以及从哪里获取新版本。': 'Configure automatic update checks and feed source.',
    '只读': 'Read-only',
    '启动时自动检查更新': 'Check for Updates on Startup',
    '只在后台检查并提示，不会自动安装': 'Checks in background and notifies only; never auto-installs',
    '已开启自动检查更新': 'Automatic update checks enabled',
    '已关闭自动检查更新': 'Automatic update checks disabled',
    '当前更新源': 'Active Update Feed',
    '官方': 'Official',
    '环境变量': 'Env Var',
    '已通过环境变量 JMV_UPDATE_FEED 指定更新源，下面的自定义地址暂不生效。': 'Update feed is overridden by JMV_UPDATE_FEED; custom URL below is inactive.',
    '自定义更新地址 / 镜像源': 'Custom Update URL / Mirror',
    '更新地址': 'Update Feed URL',
    '留空使用官方 GitHub Releases': 'Leave empty for official GitHub Releases',
    '留空使用官方 PyPI': 'Leave empty for official PyPI',
    '仅填写可信 HTTPS 镜像源；安装包与 SHA-256 校验和均来自该源。': 'Use trusted HTTPS mirrors only; both installer and SHA-256 checksum come from this source.',
    '恢复官方地址': 'Restore Official Feed',
    '更新源已保存': 'Update feed saved',
    '已保存，下次检查更新时使用这个地址。': 'Saved; will be used on next update check.',
    '已恢复官方更新源': 'Restored official update feed',
    '已恢复官方更新源。': 'Restored official update feed.',
    '更新地址必须以 https:// 开头': 'Update URL must start with https://',
    '源码模式': 'Source Mode',
    '源码模式不检查更新': 'Update checks disabled in source mode',
    '源码模式运行，不检查更新。': 'Running from source; update checks are disabled.',
    '源码模式不检查更新，请在仓库目录执行 git pull。': 'Running from source; use git pull in the repository to update.',
    '当前平台暂不支持一键更新，请从 Releases 页面下载新版本。': 'One-click update is unavailable on this platform; download from Releases.',
    '一键更新只能在运行服务的电脑上操作。': 'One-click update is only available on the host machine.',
    'Windows 安装版': 'Windows Installer',
    'Windows 便携版': 'Windows Portable',
    '独立版': 'Standalone',
    'Python 环境（pip 安装）': 'Python (pip)',
    '运行模式未知': 'Unknown runtime mode',
    '局域网扫码': 'LAN QR Code',
    '手机扫码连接': 'Connect via QR Code',
    '手机扫码访问': 'Scan on Phone',
    '手机扫码访问 / 复制地址': 'Scan QR / Copy URL',
    '手机和这台电脑连同一个 Wi-Fi，扫码即可打开。': 'Connect phone and PC to the same Wi-Fi and scan to open.',
    '手机连同一 Wi-Fi 扫码直达': 'Join the same Wi-Fi and scan to open',
    '局域网访问二维码': 'LAN Access QR Code',
    '二维码加载失败': 'Failed to load QR code',
    '二维码格式无效': 'Invalid QR code format',
    '请先登录后查看二维码': 'Sign in to view QR code',
    'OPDS 订阅源': 'OPDS Catalog Feed',
    '供原生漫画客户端只读订阅书库（OPDS 1.2 + PSE）。': 'Read-only comic catalog feed for native apps (OPDS 1.2 + PSE).',
    '已启用': 'Enabled',
    '已关闭': 'Disabled',
    '启用 OPDS 订阅源': 'Enable OPDS Feed',
    '启用 OPDS': 'Enable OPDS',
    '默认开启；关闭后所有 /opds 入口将返回 404': 'Enabled by default; when off, all /opds endpoints return 404',
    '仅可在运行服务的电脑上开关': 'Can only be toggled on the host computer',
    '局域网 OPDS 地址': 'LAN OPDS URL',
    '局域网直连': 'LAN Direct',
    '需访问密码': 'Password Required',
    'OPDS 地址已复制': 'OPDS URL copied',
    '已启用 OPDS 订阅源': 'OPDS feed enabled',
    '已关闭 OPDS 订阅源': 'OPDS feed disabled',
    '保存 OPDS 设置失败': 'Failed to save OPDS settings',
    'iPad（Panels / Chunky / YACReader）与墨水屏（KOReader）直接填入上方地址即可添加 OPDS 书源。': 'Enter the URL above in iPad (Panels / Chunky / YACReader) or e-reader (KOReader) to add this OPDS source.',
    '若开启了访问密码，客户端登录时密码框填写 jms 访问密码，用户名任意。': 'If password protection is on, enter the jms password in your client (any username works).',
    'OPDS 开关只能在运行服务的电脑上修改。': 'OPDS can only be toggled on the host computer.',
    '桌面端设置': 'Desktop Settings',
    '服务管理': 'Server Management',
    '仅在运行服务的电脑上可见。': 'Visible only on the host computer.',
    '桌面模式运行，以下设置保存在这台电脑上。': 'Running in desktop mode; settings are saved on this computer.',
    '命令行模式运行，共享目录和端口由启动参数决定。': 'Running in CLI mode; shared folder and port are set via launch arguments.',
    '共享目录': 'Shared Folder',
    '启动端口': 'Port',
    '访问端口': 'Port',
    '已运行': 'Uptime',
    '更改目录': 'Change Folder',
    '更改共享目录': 'Change Shared Folder',
    '更改端口': 'Change Port',
    '更改访问端口': 'Change Port',
    '共享目录已更改': 'Shared folder updated',
    '更改目录失败': 'Failed to change folder',
    '端口已更改': 'Port updated',
    '端口需在 1024–65535 之间': 'Port must be between 1024 and 65535',
    '端口（1024–65535）': 'Port (1024–65535)',
    '请输入数字端口': 'Please enter a numeric port',
    '文件夹路径': 'Folder Path',
    '请输入文件夹路径': 'Please enter a folder path',
    '保存并切换': 'Save & Switch',
    '保存并重启': 'Save & Restart',
    '保存后服务会在新端口重启，其他设备需要用新地址访问。': 'Server will restart on the new port; other devices must use the new URL.',
    '输入要共享的漫画文件夹绝对路径，保存后服务会自动切换到新目录。': 'Enter the absolute path of the comic folder to share; server switches automatically.',
    '请在服务器电脑上弹出的窗口中选择文件夹…': 'Select a folder in the dialog on the host computer...',
    '无法打开文件夹选择框': 'Unable to open folder picker',
    '启动时打开浏览器': 'Open Browser on Startup',
    '双击程序启动后自动打开首页': 'Automatically open home page when launching app',
    '启动时会打开浏览器': 'Browser will open on startup',
    '启动时不再打开浏览器': 'Browser will not open on startup',
    '开机自动启动': 'Launch at Login',
    '登录 Windows 后在后台运行，不打开浏览器': 'Run in background on Windows login without opening browser',
    '已开启开机自动启动': 'Launch at login enabled',
    '已关闭开机自动启动': 'Launch at login disabled',
    '打开日志目录': 'Open Logs Folder',
    '打开数据目录': 'Open Data Folder',
    '日志目录': 'Logs folder',
    '数据目录': 'Data folder',
    '退出服务': 'Quit Server',
    '退出服务？': 'Quit server?',
    '退出后所有设备都无法继续访问，需要在这台电脑上重新打开程序。': 'All devices will lose access until you launch the app again on this computer.',
    '服务已退出': 'Server stopped',
    '服务已退出。': 'Server stopped.',
    '服务已退出，可以关闭此页面。重新使用请在这台电脑上打开程序。': 'Server stopped. You may close this tab and reopen the app on this computer.',
    '退出失败': 'Failed to quit server',
    '打开失败': 'Failed to open',
    '保存失败': 'Failed to save',
    '只能在运行服务的电脑上操作': 'Only available on the host computer',
    '安装更新和服务管理只能在运行服务的电脑上操作。': 'Updates and server management are only available on the host computer.',
    '90 秒内没有检测到新版本启动。请稍后手动刷新，或在服务器电脑上重新打开程序。': 'New version did not start within 90s. Refresh manually or relaunch on host.',

    /* 收藏页、导出、盲盒、随机浏览、导演剪辑版 */
    '常用目录一键直达 · 支持多端同步': 'One-click access to favorite folders · Multi-device sync',
    '还没有收藏目录。在文件浏览页点右上角书签图标即可收藏常用目录。': 'No bookmarked folders yet. Click the bookmark icon in Files to add one.',
    '去文件浏览': 'Go to Files',
    '去浏览文件': 'Browse Files',
    '按收藏时间排列 · 最新在前': 'Sorted by favorited time · Newest first',
    '上下换收藏，左右翻原书': 'Up/Down for favorites, Left/Right for original comic',
    '从不同漫画里挑几页，合成一本选集': 'Combine favorite pages from different comics into a custom cut',
    '还没有收藏图片。阅读时长按喜欢的画面，再点「收藏图片」。': 'No favorite images yet. Long-press a page while reading and click Favorite.',
    '看本时长按喜欢的一页，再点「收藏图片」。': 'Long-press a page while reading and click Favorite.',
    '原图已移动或删除': 'Original image moved or deleted',
    '收藏时间': 'Favorited',
    '文件修改': 'Modified',
    '不可用': 'Unavailable',
    '从这页读': 'Read From Here',
    '从收藏的这一页开始阅读原本': 'Start reading original comic from this page',
    '打开来源目录': 'Open Source Folder',
    '复制原图路径': 'Copy File Path',
    '原图路径已复制': 'Image path copied',
    '无法复制，请从卡片中选择路径复制': 'Copy failed; select path manually',
    '取消收藏失败，请重试': 'Failed to unfavorite, please retry',
    '恢复收藏失败，原图可能已不存在': 'Failed to restore favorite; file may be missing',
    '已移除失效收藏记录': 'Removed missing favorite entry',
    '导出原图': 'Export Originals',
    '复制或移动收藏原图': 'Copy or move favorited originals',
    '阅读收藏': 'Read Favorites',
    '使用收藏图片': 'Use Favorite Images',
    '收藏库操作': 'Favorites Actions',
    '导出收藏原图': 'Export Favorite Originals',
    '选择目标目录，复制或移动收藏的原始文件': 'Choose a destination folder to copy or move original files',
    '关闭导出': 'Close Export',
    '导出设置': 'Export Options',
    '导出方式': 'Export Mode',
    '复制收藏': 'Copy Favorites',
    '复制后保留收藏': 'Keep favorites after copying',
    '复制并清空收藏': 'Copy & Clear Favorites',
    '保留来源文件，只清空成功记录': 'Keep source files; clear succeeded favorite records',
    '移动原图并清空收藏': 'Move Originals & Clear Favorites',
    '复制成功后，来源原图移入回收站': 'Move source originals to trash after successful copy',
    '正在读取收藏数量…': 'Counting favorites...',
    '查看收藏': 'View Favorites',
    '保留原图和收藏': 'Keeps originals & favorites',
    '同名自动加序号': 'Auto-rename duplicates',
    '目标与结果': 'Destination & Result',
    '目标文件夹': 'Destination Folder',
    '输入完整文件夹路径': 'Enter full folder path',
    '恢复当前浏览目录': 'Use current browsed folder',
    '填写服务器电脑上的路径，文件夹不存在时自动创建。': 'Enter a path on the server computer; missing folders are created automatically.',
    '原始文件，直接导出': 'Direct Original File Export',
    '无需打包，同名自动避让。完成后在这里查看结果。': 'No archiving needed; duplicate names are auto-numbered. Results appear here.',
    '实际文件复制 · 不压缩图片': 'Direct file copy · Lossless',
    '返回设置': 'Back to Options',
    '复制全部原图': 'Copy All Originals',
    '正在复制…': 'Copying...',
    '正在复制并清空…': 'Copying & clearing...',
    '正在移动原图…': 'Moving originals...',
    '复制完成': 'Copy complete',
    '移动原图完成': 'Move complete',
    '复制失败，请重试': 'Copy failed, please retry',
    '导出失败，请重试': 'Export failed, please retry',
    '请填写有效的服务器目标文件夹路径': 'Please enter a valid destination folder path on server',
    '上一本': 'Previous',
    '随机换一本': 'Random Next',
    '上一本 / 随机换一本': 'Previous / Random Next',
    '从所选页开始读': 'Read From Selected Page',
    '加入待读': 'Add to Reading List',
    '加入待读，留在本书': 'Add to list & stay',
    '待读': 'Reading List',
    '我的待读': 'My Reading List',
    '保存在当前浏览器': 'Saved in this browser',
    '切换试读图': 'Switch Preview',
    '换四张': '4 New Previews',
    '换四张试读图': 'Refresh 4 Previews',
    '抽取目录': 'Source Folder',
    '操作说明': 'How to Use',
    '盲盒选项': 'Blind Box Options',
    '试读页': 'Preview Pages',
    '轻点大图切换试读页，左滑随机换一本，右滑加入待读并换书。点浮窗外或按 Esc 返回文件浏览。': 'Tap image to switch preview, swipe left for random comic, swipe right to add to list. Click outside or press Esc to close.',
    '重新抽一批': 'Reshuffle',
    '关闭盲盒': 'Close Blind Box',
    '关闭盲盒 (Esc)': 'Close Blind Box (Esc)',
    '关闭待读': 'Close Reading List',
    '关闭选项': 'Close Options',
    '已加入待读': 'Added to reading list',
    '已移出待读': 'Removed from reading list',
    '移出待读': 'Remove from list',
    '未读': 'Unread',
    '读过': 'Read',
    '还没有待读漫画，试试在书封上向右滑。': 'Reading list is empty. Swipe right on a cover to add one.',
    '上一张': 'Prev',
    '下一张': 'Next',
    '从这页开始读': 'Read From Here',
    '换收藏': 'Switch Favorite',
    '收藏页': 'Favorites',
    '翻原书': 'Browse Book',
    '只看画面': 'Clean View',
    '只看画面 (F)': 'Clean View (F)',
    '退出大图 (Esc)': 'Exit Clean View (Esc)',
    '回到收藏页': 'Back to Favorites',
    '我的选集': 'My Cuts',
    '选集': 'Cuts',
    '新建选集': 'New Cut',
    '创建选集': 'Create Cut',
    '取消新建': 'Cancel New',
    '先建空选集': 'Create Empty Cut',
    '删除选集': 'Delete Cut',
    '重命名选集': 'Rename Cut',
    '剪辑选集': 'Edit Cut',
    '导出 CBZ': 'Export CBZ',
    '更换封面': 'Change Cover',
    '选择选集封面': 'Choose Cut Cover',
    '片段顺序': 'Clip Order',
    '把喜欢的几页拼成一本': 'Combine your favorite pages into one book',
    '可跨书选页，直接阅读或导出 CBZ。': 'Pick pages across comics to read directly or export as CBZ.',
    '正在读取收藏图片…': 'Loading favorite images...',
    '正在读取选集…': 'Loading cuts...',
    '加载更多': 'Load More',
    '加载更多收藏': 'Load More Favorites',
    '重新读取': 'Reload',
    '重新读取收藏': 'Reload Favorites',
    '先收藏一张图片': 'Favorite an image first',
    '点一张收藏图': 'Pick a favorite image',
    '选页码': 'Pick Pages',
    '添加片段': 'Add Clip',
    '移除片段': 'Remove Clip',
    '修改片段范围': 'Edit Page Range',
    '修改页码': 'Edit Pages',
    '搜索收藏中的作品名或文件名': 'Search comic title or filename in favorites',
    '搜索收藏图片': 'Search favorite images',
    '返回收藏图片': 'Back to Favorite Images',
    '正在打包…': 'Packaging...',
    '输入选集名称': 'Enter cut name',
    '请填写选集名称': 'Please enter a cut name',
    '移动原图后，对应页会失效。': 'Moving original files will invalidate linked pages.',
    '选集由所有用户共享。移动原图后，对应页会失效。': 'Cuts are shared with all users. Moving original files invalidates linked pages.',
    '访问这台服务器的设备共享选集。': 'Cuts are shared across devices on this server.',
    '封面只用于显示选集，阅读和导出 CBZ 都按原来的页序。': 'Cover is for display only; reading and CBZ export keep original page order.',

    /* 局域网消息与上传 */
    '实时同步': 'Live Sync',
    '开启桌面通知': 'Desktop Notifications',
    '有新消息 ↓': 'New messages ↓',
    '发言昵称': 'Nickname',
    '昵称': 'Nickname',
    '消息内容': 'Message',
    '输入消息…': 'Type a message...',
    '发送 (Enter)': 'Send (Enter)',
    '发送消息': 'Send message',
    'Enter 发送 · Shift+Enter 换行 · 局域网设备实时同步': 'Enter to send · Shift+Enter for newline · Live LAN sync',
    '💡 使用提示': '💡 Tips',
    '不再提示': 'Dismiss',
    '关闭使用提示': 'Close tips',
    '聊天室统计': 'Chat Stats',
    '累计消息': 'Total Messages',
    '发言人数': 'Participants',
    '活跃成员排行': 'Active Members',
    '还没有消息': 'No messages yet',
    '发送第一条消息开始对话吧': 'Send the first message to start chatting',
    '我': 'Me',
    '服务器本机': 'Host Server',
    '复制消息': 'Copy message',
    '双击复制消息': 'Double-click to copy',
    '删除消息': 'Delete message',
    '再次点击以确认删除': 'Click again to confirm delete',
    '消息已复制': 'Message copied',
    '消息已删除': 'Message deleted',
    '发送中…': 'Sending...',
    '发送失败': 'Send failed',
    '发送失败，请重试': 'Send failed, please retry',
    '重新发送': 'Resend',
    '重试中…': 'Retrying...',
    '填回编辑': 'Edit Again',
    '已开启后台桌面通知': 'Desktop notifications enabled',
    '已拒绝桌面通知，可在浏览器设置中更改': 'Desktop notifications blocked; change in browser settings',
    '上传到': 'Upload to',
    '把一个或多个图片、压缩包拖到下方区域，或点击选择文件（支持多次追加）': 'Drag images or archives below, or click to select files (appendable)',
    '拖拽一个或多个文件到此处': 'Drop one or more files here',
    '点击选择文件': 'Choose Files',
    '支持多选与继续追加，可逐项移除': 'Multi-select & append supported; remove items individually',
    '点击或拖拽选择要上传的文件': 'Click or drop files to upload',
    '尚未选择文件': 'No files selected',
    '上传进度': 'Upload Progress',
    '打开目标目录': 'Open Destination Folder',
    '重试上传': 'Retry Upload',
    '选择文件后上传': 'Select Files to Upload',
    '取消上传': 'Cancel Upload',
    '继续上传': 'Upload More',
    '上传中…': 'Uploading...',
    '准备上传…': 'Preparing upload...',
    '100% · 上传成功': '100% · Upload complete',
    '上传失败': 'Upload failed',
    '上传已取消': 'Upload cancelled',
    '已取消': 'Cancelled',
    '已发送完毕，正在写入服务器…': 'Sent, writing on server...',
    '服务器保存中…': 'Saving on server...',
    '上传 1 个文件': 'Upload 1 file',
    '请先选择需要上传的文件': 'Please select files to upload first',
    '移除此文件': 'Remove file',

    /* 新手引导 */
    '快速上手': 'Quick Start',
    '打开第一本漫画': 'Open Your First Comic',
    '挑一本': 'Pick a Comic',
    '找到装有图片的文件夹，点「看本」。': 'Open any folder with images and click "Read".',
    '换个读法': 'Choose Your Mode',
    '向下滑动阅读。展开右侧工具栏，在「阅读方式」里选单页或双页。': 'Scroll to read, or open the right toolbar to switch between Single and Double page modes.',
    '收藏喜欢的画面': 'Favorite Great Pages',
    '长按图片，点「收藏图片」。回到文件浏览，从「收藏」里打开「收藏图片」。': 'Long-press any page and tap "Favorite Image". View all saved pages under Favorites.',
    '去设置': 'Settings',
    '开始使用': 'Get Started',
    '当前服务只监听本机，手机无法访问。去掉启动参数': 'Server is listening on localhost only, unreachable from phone. Remove',
    '后重试。': 'and restart.',
    '当前服务只监听本机，手机无法访问。去掉启动参数 -H 127.0.0.1 后重试。': 'Server is listening on localhost only, unreachable from phone. Remove -H 127.0.0.1 and restart.',
    '双页翻页设置': 'Double-Page Settings',
    '单屏对开翻页': 'Spread-by-spread flip',
    '默认 100%，单屏完整贴合视口。': 'Default 100%, fits spread cleanly in viewport.',
    '加载中…': 'Loading...',
    '加载失败': 'Load Failed',
    '正在读取 OPDS 服务状态…': 'Loading OPDS service status...',
    '读取 OPDS 配置失败': 'Failed to load OPDS settings',
    '无法读取 OPDS 配置，请刷新重试': 'Failed to load OPDS settings. Please refresh and try again.',
    '压缩包为只读模式，仅展示内置元数据（如 ComicInfo.xml）。': 'Archives are read-only and only display embedded metadata (e.g. ComicInfo.xml).',
    '解锁压缩包': 'Unlock Archive',
    '输入密码解锁': 'Enter Password to Unlock',
    '压缩包已加密，请输入密码解锁': 'Archive is encrypted. Enter password to unlock.'
  };

  /* ---------- 带变量动态模板正则（有序匹配） ---------- */
  var PATTERNS = [
    /* 页数 / 话数 / 图片数 / 选中项 */
    [/^共\s*(\d+)\s*页$/, function (_, n) { return n + (n === '1' ? ' page' : ' pages'); }],
    [/^共\s*(\d+)\s*话$/, function (_, n) { return n + (n === '1' ? ' chapter' : ' chapters'); }],
    [/^共\s*(\d+)\s*张$/, function (_, n) { return n + (n === '1' ? ' image' : ' images'); }],
    [/^共\s*(\d+)\s*项$/, function (_, n) { return n + (n === '1' ? ' item' : ' items'); }],
    [/^第\s*(\d+)\s*\/\s*(\d+)\s*页$/, function (_, a, b) { return 'Page ' + a + ' / ' + b; }],
    [/^第\s*(\d+)\s*[–\-]\s*(\d+)\s*页$/, function (_, a, b) { return 'Pages ' + a + '–' + b; }],
    [/^第\s*(\d+)\s*页\s*·\s*图片操作$/, function (_, n) { return 'Page ' + n + ' · Image Actions'; }],
    [/^第\s*(\d+)\s*页，点击跳转页码$/, function (_, n) { return 'Page ' + n + ', click to jump'; }],
    [/^第\s*(\d+)\s*页前$/, function (_, n) { return 'Before page ' + n; }],
    [/^在第\s*(\d+)\s*页前插入空白页$/, function (_, n) { return 'Insert blank page before page ' + n; }],
    [/^已在第\s*(\d+)\s*页前插入空白页$/, function (_, n) { return 'Blank page inserted before page ' + n; }],
    [/^跳转到第\s*(\d+)\s*页$/, function (_, n) { return 'Jump to page ' + n; }],
    [/^第\s*(\d+)\s*页$/, function (_, n) { return 'Page ' + n; }],
    [/^已选择?\s*(\d+)\s*项$/, function (_, n) { return n + ' selected'; }],
    [/^已选择?\s*(\d+)\s*个文件$/, function (_, n) { return n + (n === '1' ? ' file' : ' files') + ' selected'; }],
    [/^上传\s*(\d+)\s*个文件$/, function (_, n) { return 'Upload ' + n + (n === '1' ? ' file' : ' files'); }],
    [/^成功上传\s*(\d+)\s*个文件$/, function (_, n) { return 'Uploaded ' + n + (n === '1' ? ' file' : ' files'); }],
    [/^疑似缺页\s*·\s*本目录\s*(\d+)\s*张\s*\/\s*全书\s*(\d+)\s*页$/, function (_, a, b) { return 'Possibly missing pages · ' + a + ' local / ' + b + ' total'; }],
    [/^本目录\s*(\d+)\s*张\s*·\s*全书\s*(\d+)P$/, function (_, a, b) { return a + ' images · ' + b + 'P total'; }],
    [/^本目录\s*(\d+)\s*张\s*·\s*全书\s*(\d+)\s*页$/, function (_, a, b) { return a + ' images · ' + b + ' pages total'; }],
    [/^全书\s*(\d+)\s*页\s*·\s*本目录\s*(\d+)\s*张$/, function (_, a, b) { return a + ' pages total · ' + b + ' images'; }],
    [/^本目录\s*(\d+)\s*张$/, function (_, n) { return n + (n === '1' ? ' image' : ' images'); }],
    [/^(\d+)\s*张\s*\/\s*(\d+)P$/, function (_, a, b) { return a + ' imgs / ' + b + 'P'; }],
    [/^(\d+)\s*张$/, function (_, n) { return n + (n === '1' ? ' image' : ' images'); }],
    [/^(\d+)\s*项$/, function (_, n) { return n + (n === '1' ? ' item' : ' items'); }],
    [/^(\d+)\s*条$/, function (_, n) { return n; }],
    [/^加载全部[：:]\s*(\d+)\s*\/\s*(\d+)$/, function (_, a, b) { return 'Load all: ' + a + '/' + b; }],
    [/^已加载\s*(\d+)\s*\/\s*(\d+)\s*张$/, function (_, a, b) { return 'Loaded ' + a + '/' + b + ' images'; }],
    [/^提前\s*(\d+)\s*页$/, function (_, n) { return n + ' pages ahead'; }],
    [/^预加载页数[：:]\s*(.+)$/, function (_, v) { return 'Preload pages: ' + (v === '自动' ? 'Auto' : v); }],
    [/^上次看到[：:]\s*第\s*(\d+)\s*页$/, function (_, n) { return 'Last read: Page ' + n; }],
    [/^有\s*(\d+)\s*条新消息\s*↓$/, function (_, n) { return n + ' new messages ↓'; }],
    [/^正在校对\s*(\d+)\s*\/\s*(\d+)$/, function (_, a, b) { return 'Proofing ' + a + ' / ' + b; }],
    [/^全部章节（共\s*(\d+)\s*话）$/, function (_, n) { return 'All chapters (' + n + ')'; }],
    [/^(\d+)\s*个收藏目录\s*·$/, function (_, n) { return n + ' bookmarked folders ·'; }],
    [/^(\d+)\s*张收藏图片（(\d+)\s*张可用）$/, function (_, a, b) { return a + ' favorites (' + b + ' available)'; }],
    [/^共\s*(\d+)\s*个片段\s*·\s*(\d+)\s*页$/, function (_, a, b) { return a + ' clips · ' + b + ' pages'; }],
    [/^共\s*(\d+)\s*张收藏图片$/, function (_, n) { return n + ' favorite images'; }],

    /* 标题与版本提示 */
    [/^看本\s*·\s*(.+)$/, function (_, title) { return 'Reader · ' + title; }],
    [/^(.+?)\s*·\s*看本$/, function (_, title) { return (DICT[title] || title) + ' · Reader'; }],
    [/^本地看本\s*·\s*v([^\s]+)\s*→\s*v([^\s]+)$/, function (_, cur, latest) { return 'Local Reader · v' + cur + ' → v' + latest; }],
    [/^本地看本\s*·\s*v([^\s]+)$/, function (_, cur) { return 'Local Reader · v' + cur; }],
    [/^设置（有新版本\s*v([^）]+)）$/, function (_, v) { return 'Settings (Update v' + v + ')'; }],
    [/^有新版本\s*v([^，]+)，可在设置\s*·\s*关于与更新中查看$/, function (_, v) { return 'New version v' + v + ' available in Settings · About & Updates'; }],
    [/^(.+?)\s*·\s*桌面模式$/, function (_, mode) { return (DICT[mode] || mode) + ' · Desktop Mode'; }],
    [/^发布于\s*(.+)$/, function (_, dt) { return 'Published ' + dt; }],
    [/^安装包\s*(.+)$/, function (_, sz) { return 'Installer ' + sz; }],
    [/^上次检查\s*(.+)$/, function (_, dt) { return 'Last checked ' + dt; }],
    [/^当前版本\s*v([^\s，。]+)(.*)$/, function (_, v, rest) { return 'Current v' + v + translateTail(rest); }],
    [/^发现新版本\s*v([^\s，。]+)(.*)$/, function (_, v, rest) { return 'New version v' + v + translateTail(rest); }],
    [/^更新到\s*v([^\s，。]+)$/, function (_, v) { return 'Update to v' + v; }],
    [/^已更新到\s*v([^\s，。]+)(.*)$/, function (_, v, rest) { return 'Updated to v' + v + translateTail(rest); }],
    [/^最新发布\s*v([^\s，。]+)$/, function (_, v) { return 'Latest release v' + v; }],
    [/^(\d+)\s*天\s*(\d+)\s*小时$/, function (_, d, h) { return d + 'd ' + h + 'h'; }],
    [/^(\d+)\s*小时\s*(\d+)\s*分钟$/, function (_, h, m) { return h + 'h ' + m + 'm'; }],
    [/^(\d+)\s*分钟$/, function (_, m) { return m + 'm'; }],

    /* 文件列表 / 压缩包 / 元数据 / 外设动态文案 */
    [/^(.+?)\s*需要密码才能浏览或阅读$/, function (_, name) { return name + ' requires a password to browse or read'; }],
    [/^(.+?)\s*的更多操作$/, function (_, name) { return 'More actions for ' + name; }],
    [/^返回\s+(.+)$/, function (_, name) { return 'Back to ' + name; }],
    [/^查看\s+(.+)$/, function (_, name) { return 'View ' + name; }],
    [/^按作者筛选[：:]\s*(.+)$/, function (_, v) { return 'Filter by author: ' + v; }],
    [/^按标签筛选[：:]\s*(.+)$/, function (_, v) { return 'Filter by tag: ' + v; }],
    [/^筛选[：:]\s*(.+)$/, function (_, v) { return 'Filter: ' + v; }],
    [/^元数据来源[：:]\s*(.+)$/, function (_, v) { return 'Metadata source: ' + v; }],
    [/^元数据文件[：:]\s*(.+)$/, function (_, v) { return 'Metadata file: ' + v; }],
    [/^识别到编号\s*JM(\d+)，点击补全漫画信息$/, function (_, id) { return 'Detected JM' + id + ', click to fetch comic info'; }],
    [/^已保存漫画信息[：:]\s*JM(\d+)$/, function (_, id) { return 'Saved comic info: JM' + id; }],
    [/^已更新漫画信息[：:]\s*JM(\d+)$/, function (_, id) { return 'Updated comic info: JM' + id; }],
    [/^手机扫码访问，局域网地址\s*(.+)$/, function (_, addr) { return 'Scan QR on phone, LAN ' + addr; }],
    [/^已连接\s*·\s*(.+)$/, function (_, name) { return 'Connected · ' + name; }],
    [/^已连接手柄[：:]\s*(.+)$/, function (_, name) { return 'Gamepad connected: ' + name; }],
    [/^主题色\s*(#[0-9a-fA-F]{6})$/, function (_, hex) { return 'Accent color ' + hex; }],
    [/^同步范围[：:]\s*(.+)$/, function (_, scopes) { return 'Sync scopes: ' + translateScopeList(scopes); }],
    [/^服务器已关闭；范围[：:]\s*(.+)$/, function (_, scopes) { return 'Server sync off; scopes: ' + translateScopeList(scopes); }],
    [/^检查更新失败[：:]\s*(.+)$/, function (_, err) { return 'Update check failed: ' + err; }],
    [/^更新失败[：:]\s*(.+)$/, function (_, err) { return 'Update failed: ' + err; }],
    [/^操作失败[：:]\s*(.+)$/, function (_, err) { return 'Operation failed: ' + err; }],
    [/^移动失败[：:]\s*(.+)$/, function (_, err) { return 'Move failed: ' + err; }],
    [/^复制失败，请手动复制[：:]\s*(.+)$/, function (_, val) { return 'Copy failed, please copy manually: ' + val; }],
    [/^已创建\s*“(.+)”$/, function (_, name) { return 'Created "' + name + '"'; }],
    [/^已重命名为\s*“(.+)”$/, function (_, name) { return 'Renamed to "' + name + '"'; }],
    [/^已移入回收站\s*“(.+)”$/, function (_, name) { return 'Moved "' + name + '" to trash'; }],
    [/^把\s*“(.+)”\s*移动到[：:]$/, function (_, name) { return 'Move "' + name + '" to:'; }],
    [/^即将连播下本[：:]\s*(.+)$/, function (_, name) { return 'Next up: ' + name; }],
    [/^已连播下一本[：:]《(.+)》$/, function (_, name) { return 'Switched to next comic: "' + name + '"'; }],
    [/^已选[：:]\s*(.+)$/, function (_, val) { return 'Selected: ' + translateText(val); }],
    [/^总大小[：:]\s*(.+)$/, function (_, val) { return 'Total size: ' + val; }],
    [/^类型[：:]\s*(.+)$/, function (_, val) { return 'Type: ' + val; }],
    [/^目标[：:]\s*(.+)$/, function (_, val) { return 'Destination: ' + val; }],
    [/^(视频|图片|元数据|文件)\s*·\s*([A-Za-z0-9]+)$/, function (_, kind, ext) { return (DICT[kind] || kind) + ' · ' + ext; }],
    [/^已在服务器电脑上打开\s*(.+)$/, function (_, target) { return 'Opened ' + (DICT[target] || target) + ' on host computer'; }]
  ];

  function translateTail(rest) {
    if (!rest) return '';
    var map = {
      '，可以一键更新。': ' — one-click update ready.',
      '，复制下方命令到终端升级。': ' — copy the command below to upgrade.',
      '，请在服务器电脑上更新。': ' — please update on the host computer.',
      '，请前往发布页下载。': ' — download from the Releases page.',
      '，正在刷新页面…': ', reloading page...',
      '，正在跳转到新地址…': ', redirecting to new URL...'
    };
    if (map[rest]) return map[rest];
    if (rest.charAt(0) === '。') return '. ' + translateText(rest.slice(1));
    return rest;
  }

  function translateScopeList(scopes) {
    return String(scopes || '')
      .split(/[、,，]/)
      .map(function (s) {
        var trimmed = s.trim();
        return DICT[trimmed] || trimmed;
      })
      .join(', ');
  }

  /* ---------- 核心文本翻译（保持空白、仅匹配词典/模板） ---------- */
  function translateText(input) {
    if (input == null) return '';
    var raw = String(input);
    if (!raw || !CJK_RE.test(raw)) return raw;

    var match = /^(\s*)([\s\S]*?)(\s*)$/.exec(raw);
    if (!match) return raw;
    var lead = match[1];
    var core = match[2];
    var tail = match[3];
    if (!core) return raw;

    if (Object.prototype.hasOwnProperty.call(DICT, core)) {
      return lead + DICT[core] + tail;
    }

    var collapsed = core.replace(/\s+/g, ' ');
    if (collapsed !== core && Object.prototype.hasOwnProperty.call(DICT, collapsed)) {
      return lead + DICT[collapsed] + tail;
    }

    for (var i = 0; i < PATTERNS.length; i++) {
      var re = PATTERNS[i][0];
      var fn = PATTERNS[i][1];
      if (re.test(collapsed)) {
        return lead + collapsed.replace(re, fn) + tail;
      }
    }

    return raw;
  }

  /* ---------- 语言读取 / 持久化 ---------- */
  function normalizeLang(val) {
    return String(val || '').toLowerCase() === 'en' ? 'en' : 'zh';
  }

  function readCookieLang() {
    try {
      var cookie = (typeof document !== 'undefined' && document.cookie) || '';
      var m = /(?:^|;\s*)jmv_lang=(zh|en)(?:;|$)/i.exec(cookie);
      return m ? m[1].toLowerCase() : '';
    } catch (e) {
      return '';
    }
  }

  function readInitialLang() {
    try {
      var saved = localStorage.getItem(STORAGE_KEY);
      if (saved === 'en' || saved === 'zh') return saved;
    } catch (e) {}
    var ck = readCookieLang();
    if (ck === 'en' || ck === 'zh') return ck;
    return 'zh';
  }

  function writeCookieLang(lang) {
    try {
      if (typeof document !== 'undefined') {
        document.cookie = COOKIE_KEY + '=' + lang + '; path=/; max-age=31536000; SameSite=Lax';
      }
    } catch (e) {}
  }

  function syncHtmlLang(lang) {
    if (typeof document === 'undefined' || !document.documentElement) return;
    document.documentElement.lang = lang === 'en' ? 'en' : 'zh-CN';
    document.documentElement.setAttribute('data-lang', lang);
  }

  /* ---------- DOM 翻译与无损还原（WeakMap 记录原始文本） ---------- */
  var currentLang = readInitialLang();
  var origTextMap = new WeakMap(); // TextNode -> { orig, translated }
  var origAttrMap = new WeakMap(); // Element -> { [attr]: { orig, translated } }
  var origDocTitle = null;         // { orig, translated }
  var observer = null;
  var isApplying = false;
  var hasEverTranslated = false;

  function isSkippedElement(el) {
    if (!el || el.nodeType !== 1) return false;
    if (SKIP_TAGS[el.tagName]) return true;
    try {
      if (typeof el.matches === 'function' && el.matches(SKIP_SELECTOR)) return true;
      if (typeof el.closest === 'function' && el.closest(SKIP_SELECTOR)) return true;
    } catch (e) {}
    return false;
  }

  function isSkippedNode(node) {
    if (!node) return true;
    var el = node.nodeType === 1 ? node : node.parentElement || node.parentNode;
    if (!el || el.nodeType !== 1) return false;
    return isSkippedElement(el);
  }

  function translateTextNode(node) {
    if (!node || node.nodeType !== 3) return;
    if (isSkippedNode(node)) return;
    var val = node.nodeValue;
    if (!val) return;
    var rec = origTextMap.get(node);
    if (rec && val === rec.translated) return;
    if (!CJK_RE.test(val)) return;
    var out = translateText(val);
    if (out !== val) {
      origTextMap.set(node, { orig: val, translated: out });
      node.nodeValue = out;
      hasEverTranslated = true;
    }
  }

  function restoreTextNode(node) {
    if (!node || node.nodeType !== 3) return;
    var rec = origTextMap.get(node);
    if (!rec) return;
    if (node.nodeValue === rec.translated) {
      node.nodeValue = rec.orig;
    }
    origTextMap.delete(node);
  }

  function translateElementAttrs(el) {
    if (!el || el.nodeType !== 1) return;
    if (SKIP_TAGS[el.tagName]) return;
    /* 对 .no-i18n 等跳过元素，不翻译其属性；但 #crumbsView 本身的 title 允许翻译 */
    var skipSelf = isSkippedElement(el);
    if (skipSelf) return;
    var map = origAttrMap.get(el);
    for (var i = 0; i < TRANSLATABLE_ATTRS.length; i++) {
      var attr = TRANSLATABLE_ATTRS[i];
      if (!el.hasAttribute || !el.hasAttribute(attr)) continue;
      var val = el.getAttribute(attr);
      if (!val) continue;
      if (map && map[attr] && val === map[attr].translated) continue;
      if (!CJK_RE.test(val)) continue;
      var out = translateText(val);
      if (out !== val) {
        if (!map) {
          map = {};
          origAttrMap.set(el, map);
        }
        map[attr] = { orig: val, translated: out };
        el.setAttribute(attr, out);
        hasEverTranslated = true;
      }
    }
    /* img[alt="第 N 页"] 这类通用页码 alt 翻译，不动漫画名 alt */
    if (el.tagName === 'IMG' && el.hasAttribute && el.hasAttribute('alt')) {
      var altVal = el.getAttribute('alt');
      if (altVal && /^第\s*\d+\s*页$/.test(altVal)) {
        if (!map || !map.alt || altVal !== map.alt.translated) {
          var altOut = translateText(altVal);
          if (altOut !== altVal) {
            if (!map) {
              map = {};
              origAttrMap.set(el, map);
            }
            map.alt = { orig: altVal, translated: altOut };
            el.setAttribute('alt', altOut);
            hasEverTranslated = true;
          }
        }
      }
    }
  }

  function restoreElementAttrs(el) {
    if (!el || el.nodeType !== 1) return;
    var map = origAttrMap.get(el);
    if (!map) return;
    var keys = Object.keys(map);
    for (var i = 0; i < keys.length; i++) {
      var attr = keys[i];
      var rec = map[attr];
      if (el.getAttribute(attr) === rec.translated) {
        el.setAttribute(attr, rec.orig);
      }
    }
    origAttrMap.delete(el);
  }

  function translateDocTitle() {
    if (typeof document === 'undefined' || !document.title) return;
    var cur = document.title;
    if (origDocTitle && cur === origDocTitle.translated) return;
    if (!CJK_RE.test(cur)) return;
    var out = translateText(cur);
    if (out !== cur) {
      origDocTitle = { orig: cur, translated: out };
      document.title = out;
      hasEverTranslated = true;
    }
  }

  function restoreDocTitle() {
    if (typeof document === 'undefined' || !origDocTitle) return;
    if (document.title === origDocTitle.translated) {
      document.title = origDocTitle.orig;
    }
    origDocTitle = null;
  }

  function walkTree(root, mode) {
    if (!root) return;
    var isDoc = root.nodeType === 9;
    var start = isDoc ? (root.body || root.documentElement) : root;
    if (!start) return;

    if (isDoc) {
      if (mode === 'en') translateDocTitle();
      else restoreDocTitle();
    }

    var stack = [start];
    while (stack.length) {
      var node = stack.pop();
      if (!node) continue;
      if (node.nodeType === 3) {
        if (mode === 'en') translateTextNode(node);
        else restoreTextNode(node);
      } else if (node.nodeType === 1) {
        if (mode === 'en') {
          if (SKIP_TAGS[node.tagName] || isSkippedElement(node)) continue;
          translateElementAttrs(node);
        } else {
          restoreElementAttrs(node);
        }
        var children = node.childNodes;
        if (children && children.length) {
          for (var i = children.length - 1; i >= 0; i--) {
            stack.push(children[i]);
          }
        }
      }
    }
  }

  function applyDom(root) {
    var target = root || (typeof document !== 'undefined' ? document : null);
    if (!target) return;
    if (currentLang === 'zh') {
      if (!hasEverTranslated) return;
      isApplying = true;
      try {
        walkTree(target, 'zh');
      } finally {
        isApplying = false;
      }
      return;
    }
    isApplying = true;
    try {
      walkTree(target, 'en');
    } finally {
      isApplying = false;
    }
  }

  /* ---------- 轻量 MutationObserver（仅 'en' 模式开启） ---------- */
  function startObserver() {
    if (observer || typeof MutationObserver !== 'function' || typeof document === 'undefined') return;
    var root = document.documentElement || document.body;
    if (!root) return;
    observer = new MutationObserver(function (mutations) {
      if (isApplying || currentLang !== 'en') return;
      isApplying = true;
      try {
        for (var i = 0; i < mutations.length; i++) {
          var m = mutations[i];
          if (m.type === 'childList') {
            if (m.target && m.target.tagName === 'TITLE') {
              translateDocTitle();
              continue;
            }
            var added = m.addedNodes;
            if (added && added.length) {
              for (var j = 0; j < added.length; j++) {
                walkTree(added[j], 'en');
              }
            }
          } else if (m.type === 'characterData') {
            if (m.target && m.target.parentElement && m.target.parentElement.tagName === 'TITLE') {
              translateDocTitle();
            } else {
              translateTextNode(m.target);
            }
          } else if (m.type === 'attributes') {
            translateElementAttrs(m.target);
          }
        }
      } finally {
        isApplying = false;
      }
    });
    observer.observe(root, {
      childList: true,
      subtree: true,
      characterData: true,
      attributes: true,
      attributeFilter: TRANSLATABLE_ATTRS
    });
  }

  function stopObserver() {
    if (!observer) return;
    observer.disconnect();
    observer = null;
  }

  /* ---------- 快捷语言切换器（仅登录页右上角） ---------- */
  function ensureQuickSwitcherStyle() {
    if (typeof document === 'undefined' || !document.head) return;
    if (document.getElementById('jmv-i18n-style')) return;
    var style = document.createElement('style');
    style.id = 'jmv-i18n-style';
    style.textContent =
      '.jmv-lang-pill{display:inline-flex;align-items:center;padding:2px;border:1px solid var(--border);border-radius:999px;background:var(--bg-sunken, var(--bg-elevated));gap:2px;flex-shrink:0;}' +
      '.jmv-lang-pill button{border:0;background:transparent;color:var(--text-secondary);font-size:11.5px;font-weight:600;line-height:1;padding:5px 8px;border-radius:999px;cursor:pointer;transition:background-color .15s,color .15s;}' +
      '.jmv-lang-pill button:hover{color:var(--text);}' +
      '.jmv-lang-pill button.is-active{background:var(--brand);color:var(--bg-elevated, #ffffff);}' +
      '.jmv-lang-pill button:focus-visible{outline:none;box-shadow:0 0 0 2px var(--brand-ring);}' +
      '.theme-fab.has-lang-fab{display:inline-flex;align-items:center;gap:10px;}';
    document.head.appendChild(style);
  }

  function createLangPill(id) {
    var wrap = document.createElement('div');
    wrap.className = 'jmv-lang-pill no-i18n';
    if (id) wrap.id = id;
    wrap.setAttribute('role', 'group');
    wrap.setAttribute('aria-label', 'Language / 界面语言');

    var zhBtn = document.createElement('button');
    zhBtn.type = 'button';
    zhBtn.setAttribute('data-jmv-lang-btn', 'zh');
    zhBtn.textContent = '中';

    var enBtn = document.createElement('button');
    enBtn.type = 'button';
    enBtn.setAttribute('data-jmv-lang-btn', 'en');
    enBtn.textContent = 'EN';

    wrap.appendChild(zhBtn);
    wrap.appendChild(enBtn);
    wrap.addEventListener('click', function (e) {
      var btn = e.target && e.target.closest ? e.target.closest('[data-jmv-lang-btn]') : null;
      if (!btn) return;
      setLang(btn.getAttribute('data-jmv-lang-btn'));
    });
    return wrap;
  }

  function syncSwitcherControls() {
    if (typeof document === 'undefined' || !document.querySelectorAll) return;
    document.querySelectorAll('[data-jmv-lang-btn]').forEach(function (btn) {
      var active = btn.getAttribute('data-jmv-lang-btn') === currentLang;
      btn.classList.toggle('is-active', active);
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      if (btn.getAttribute('role') === 'radio') {
        btn.setAttribute('aria-checked', active ? 'true' : 'false');
      }
    });
  }

  function mountQuickSwitchers() {
    if (typeof document === 'undefined' || !document.querySelector) return;

    /* 仅在登录页右上角 .theme-fab 挂载快捷切换；主侧栏保持极简，由 /settings#appearance 承载 */
    var fab = document.querySelector('.theme-fab');
    if (fab && !fab.querySelector('#loginLangPill')) {
      ensureQuickSwitcherStyle();
      fab.classList.add('has-lang-fab');
      fab.insertBefore(createLangPill('loginLangPill'), fab.firstChild);
    }

    syncSwitcherControls();
  }

  /* ---------- 公共 API ---------- */
  function getLang() {
    return currentLang;
  }

  function setLang(lang, options) {
    var next = normalizeLang(lang);
    var opts = options || {};
    var changed = next !== currentLang;
    currentLang = next;

    if (!opts.skipStorage) {
      try { localStorage.setItem(STORAGE_KEY, next); } catch (e) {}
    }
    writeCookieLang(next);
    syncHtmlLang(next);

    if (next === 'en') {
      applyDom(typeof document !== 'undefined' ? document : null);
      startObserver();
    } else {
      stopObserver();
      applyDom(typeof document !== 'undefined' ? document : null);
    }

    syncSwitcherControls();

    if (changed && typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
      try {
        if (typeof CustomEvent === 'function') {
          window.dispatchEvent(new CustomEvent('jmv:lang-change', { detail: { lang: next } }));
        }
      } catch (e) {}
    }
    return next;
  }

  function t(text) {
    if (currentLang !== 'en') return text == null ? '' : String(text);
    return translateText(text);
  }

  var api = {
    getLang: getLang,
    setLang: setLang,
    t: t,
    translateText: translateText,
    applyDom: applyDom,
    mountQuickSwitchers: mountQuickSwitchers,
    syncSwitcherControls: syncSwitcherControls,
    DICT: DICT,
    PATTERNS: PATTERNS,
    SKIP_SELECTOR: SKIP_SELECTOR
  };

  if (typeof window !== 'undefined') {
    window.JmvI18n = api;
  }

  /* ---------- 启动初始化（默认中文零 DOM 扫描开销） ---------- */
  syncHtmlLang(currentLang);

  function onReady() {
    mountQuickSwitchers();
    if (currentLang === 'en') {
      applyDom(document);
      startObserver();
    }
  }

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', onReady);
    } else {
      onReady();
    }
  }

  /* 监听 JmvPrefs 的 preference-change 事件（例如恢复全部偏好默认值时重置回中文） */
  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    window.addEventListener('jmv:preference-change', function (e) {
      if (!e || !e.detail || e.detail.name !== 'language') return;
      var next = normalizeLang(e.detail.value);
      if (next !== currentLang) {
        setLang(next, { skipStorage: true });
      }
    });
  }
})();
