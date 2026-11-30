import QtQuick
import "tablehit.js" as TableHit

// 表行点击区。完整说明见 docs/dev/qml-notes.md。

MouseArea {
    id: root

    //: 单行高度；行起点之间的间距 = `rowHeight` + `rowSpacing`
    required property real rowHeight
    //: 行间距（对齐 `ListView.spacing`；`TableView` 恒为 0）
    property real rowSpacing: 0

    /* 列宽函数 function(col) -> real；返回 0 的列被跳过（隐藏列）。
     * 传 null 表示「整行就是一格」（ListView 行卡片），列号恒为 0。 */
    property var columnWidth: null

    //: 行数上限（超出视为空白区不派发）。默认自动取所属表的行数，一般不必传。
    property int rowCountOverride: -1

    /* 它盖在哪张表上。默认沿父链自己找，**覆盖式用法必须显式传**。
     *
     * 覆盖式（把点击区当兄弟节点盖在表上、靠声明顺序压在内容之上）时父链里没有表 ——
     * `FSummaryTable` 就是这么用的：它要盖住 ListView 但不能挤进 delegate 的层叠顺序里。
     * 不传的话找不到表，行数上限失效、`contentY` 也补不上，滚过就点错行。
     */
    property var owner: null

    //: 单击**立即派发**，不为了等双击而拖延。
    //:
    //: 实测过「按住等双击间隔再派发单击」的版本：主表单击→选中从 25ms 变成 431ms，
    //: 肉眼就是卡。旧实现（`TapHandler` 同时挂单/双击）实测单击也是 25ms ——
    //: Qt 并不为双击延迟 `singleTapped`。所以双击的代价就是单击也会执行一次，
    //: 与旧实现「两个 handler 都声明了」的语义一致。
    signal rowClicked(int row, int column)
    signal rowRightClicked(int row, int column, real x, real y)
    signal rowDoubleClicked(int row, int column)

    acceptedButtons: Qt.LeftButton | Qt.RightButton

    //: 按下时解析出的命中（-1 = 落在空白区）
    property int pressRow: -1
    property int pressColumn: -1
    //: 诊断用：按下时的原始位置（内容坐标）
    property real pressY: -1

    /* 最近一次按下的键盘修饰键（`Qt.ControlModifier` / `Qt.ShiftModifier`）。
     *
     * 三个点击信号本身不带它，而「Ctrl 切换 / Shift 连选」这类多选语义只有
     * `MouseArea` 的 `mouse.modifiers` 拿得到 —— 点击区是**覆盖式**的，调用方
     * 摸不到那个 MouseArea。所以在按下时记一份给调用方读，**不扩信号签名**
     * （扩了每个既有调用点都要跟着改）。 */
    property int lastModifiers: 0

    /* 所属的表 —— 显式传了就用它，否则沿父链找。
     * 行数上限直接取它的 `rows`（TableView）/ `count`（ListView），
     * 调用方不必再为了「最后一行以下算空白」多传一个参数。 */
    readonly property var ownerList: {
        if (root.owner !== null)
            return root.owner
        let node = root.parent
        while (node !== null) {
            if (typeof node.rowHeightProvider === "function" || typeof node.count === "number")
                return node
            node = node.parent
        }
        return null
    }

    readonly property int effectiveRowCount: {
        if (root.rowCountOverride >= 0)
            return root.rowCountOverride
        const owner = root.ownerList
        if (owner === null)
            return 0
        if (typeof owner.rows === "number")
            return owner.rows
        return typeof owner.count === "number" ? owner.count : 0
    }

    readonly property real rowStride: root.rowHeight + root.rowSpacing

    //: 本组件是不是挂在宿主的 `contentItem` 底下（`TableView` 是，`ListView` 不是）
    function _underContentItem(item, content) {
        let node = item
        while (node !== null) {
            if (node === content)
                return true
            node = node.parent
        }
        return false
    }

    /* 事件坐标要补的偏移量。
     *
     * 挂在 `contentItem` 下（`TableView`）：坐标已随内容平移过，补 0。
     * 挂在表本体上（`ListView`）：坐标是视口的，要加上当前 contentY / contentX，
     * 否则滚过之后按 y 算出的行号会少算「已经滚过去的行数」。
     */
    readonly property real contentOffsetY: {
        const owner = root.ownerList
        if (owner === null)
            return 0
        const content = owner.contentItem
        return content !== null && root._underContentItem(root.parent, content) ? 0 : owner.contentY
    }

    readonly property real contentOffsetX: {
        const owner = root.ownerList
        if (owner === null)
            return 0
        const content = owner.contentItem
        return content !== null && root._underContentItem(root.parent, content) ? 0 : owner.contentX
    }

    function rowAt(y: real): int {
        return TableHit.rowAt(y, root.contentOffsetY, root.rowStride)
    }

    function columnAt(x: real): int {
        if (root.columnWidth === null)
            return 0
        return TableHit.columnAt(x, root.contentOffsetX, root.columnWidth)
    }

    function _inRange(row: int, column: int): bool {
        if (row < 0 || column < 0)
            return false
        return !(root.effectiveRowCount > 0 && row >= root.effectiveRowCount)
    }

    onPressed: function (mouse) {
        root.pressY = mouse.y
        root.pressRow = root.rowAt(mouse.y)
        root.pressColumn = root.columnAt(mouse.x)
        // 多选语义（Ctrl 切换 / Shift 连选）要在**点击**时读到它，见 `lastModifiers`
        root.lastModifiers = mouse.modifiers
    }

    // 拖动超过阈值时 MouseArea 收到 canceled（Flickable 抢走手势），不会走到这里——
    // 所以「拖 = 滚动」「点 = 选中」两不误。
    onClicked: function (mouse) {
        if (!root._inRange(root.pressRow, root.pressColumn))
            return
        if (mouse.button === Qt.RightButton) {
            root.rowRightClicked(root.pressRow, root.pressColumn, mouse.x, mouse.y)
            return
        }
        root.rowClicked(root.pressRow, root.pressColumn)
    }

    /* 双击：用**按下时**的行列（`mouse` 的位置在内容移动后可能已指向别的行）。
     * Qt 对双击**不发**第一次的 `clicked`，所以双击只跑双击这一次动作。 */
    onDoubleClicked: function (mouse) {
        if (!root._inRange(root.pressRow, root.pressColumn))
            return
        root.rowDoubleClicked(root.pressRow, root.pressColumn)
    }
}
