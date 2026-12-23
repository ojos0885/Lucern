"""Bilingual discrete math cases (units 3–4), keyed by the sub-KC suffix in unit order."""

CASES = {
    "u03.t01.s1": (
        (
            "每添一条边会改变几个度？",
            ("从孤立点开始", "各点的度", "度数和"),
            "取四个顶点 a、b、c、d。每条无向边贡献两个端点，所以度数和是边数的两倍，奇度点必成偶数个。",
            (
                ("加入 ab", "1, 1, 0, 0", "2", "a 和 b 各多一个端点，出现两个奇度点。"),
                ("再加 bc", "1, 2, 1, 0", "4", "b 的度由奇变偶，c 由偶变奇，奇度点仍有两个。"),
                ("再加 ca", "2, 2, 2, 0", "6", "闭合三角形后各点的度都是偶数，孤立点 d 的度为 0。"),
                ("再加 bd", "2, 3, 2, 1", "8", "现在 b 和 d 是仅有的奇度点。四条边对应八个端点。"),
            ),
        ),
        (
            "What changes when you add an edge?",
            ("Add in order", "Degrees a,b,c,d", "Degree sum"),
            "Start with four isolated vertices. Each undirected edge contributes two ends, so the degree sum is twice the edge count. An even number of vertices have odd degree.",
            (
                (
                    "Add ab",
                    "1, 1, 0, 0",
                    "2",
                    "Both a and b gain an end. There are two odd-degree vertices.",
                ),
                (
                    "Then bc",
                    "1, 2, 1, 0",
                    "4",
                    "Vertex b becomes even and c becomes odd. The count of odd vertices stays at two.",
                ),
                (
                    "Then ca",
                    "2, 2, 2, 0",
                    "6",
                    "Closing the triangle leaves all degrees even, including degree zero at d.",
                ),
                (
                    "Then bd",
                    "2, 3, 2, 1",
                    "8",
                    "Now only b and d have odd degree. The four edges account for eight ends.",
                ),
            ),
        ),
    ),
    "u03.t01.s2": (
        (
            "怎样快速排除不可能的图？",
            ("候选数据", "先检查", "能否实现"),
            "有向边各贡献一次出度、一次入度。无向简单图须满足度数和为偶数，每点的度至多为顶点数减一。",
            (
                (
                    "有向，总出度 4",
                    "总入度 3",
                    "不能",
                    "把一条箭头记到出度总和时，也必须记到入度总和。",
                ),
                (
                    "四点完全图",
                    "4×3÷2 = 6",
                    "六条边",
                    "每点与另外三点相连。按端点数边时，每条无向边被数了两次。",
                ),
                (
                    "3, 3, 1, 1",
                    "两个点度为 3",
                    "不能",
                    "在四点简单图中，两个度为 3 的点都要连到其余两点，后两点的度至少是 2。",
                ),
                (
                    "2, 2, 1, 1",
                    "排成四点路径",
                    "能",
                    "把四点依次连成一条链，内部两点度为 2，端点度为 1。",
                ),
            ),
        ),
        (
            "Can these degree data describe a graph?",
            ("Proposed data", "Check first", "Possible?"),
            "Every directed arrow has one tail and one head. In a simple undirected graph the sum of degrees is even and no degree exceeds the number of other vertices.",
            (
                (
                    "Directed, 4 tails",
                    "3 heads",
                    "No",
                    "Each directed edge must be counted once at its tail and once at its head.",
                ),
                (
                    "Complete on 4",
                    "4×3÷2 = 6",
                    "Yes, six edges",
                    "Each vertex has three neighbors. Summing over endpoints counts every undirected edge twice.",
                ),
                (
                    "3, 3, 1, 1",
                    "Two full degrees",
                    "No",
                    "Each degree-three vertex must touch both other vertices, forcing their degrees to be at least two.",
                ),
                (
                    "2, 2, 1, 1",
                    "Path of four",
                    "Yes",
                    "In a path on four vertices, the two internal vertices have degree two and the ends have degree one.",
                ),
            ),
        ),
    ),
    "u03.t01.s3": (
        (
            "邻接矩阵平方在数什么？",
            ("路径 a—b—c", "两步走法", "矩阵平方的值"),
            "矩阵幂计算指定长度的游走，可以重复顶点或边。图同构要保留连边关系，度序列相同还不足以证明同构。",
            (
                (
                    "从 a 到 c",
                    "a→b→c",
                    "1",
                    "可能的中间点只有 b，所以 A² 在第 a 行第 c 列的值为 1。",
                ),
                ("从 a 回 a", "a→b→a", "1", "原路返回也要计入，这正是游走与简单路径的区别。"),
                (
                    "从 b 回 b",
                    "经 a 或经 c",
                    "2",
                    "中间点有两个，各贡献一次。无向简单图中 A² 的对角元就是顶点的度。",
                ),
                (
                    "从 a 到 b",
                    "没有两步走法",
                    "0",
                    "a 与 b 有直接边，却不能恰好走两步到达。比较同构时要比较相应长度的游走。",
                ),
            ),
        ),
        (
            "What does a squared adjacency matrix count?",
            ("Path a—b—c", "Two-step walks", "Entry of A²"),
            "Matrix powers count walks of a given length, allowing repeated vertices and edges. An isomorphism preserves adjacency. Equal degree lists alone cannot prove one.",
            (
                (
                    "a to c",
                    "a→b→c",
                    "1",
                    "Only b can serve as the intermediate vertex, so row a, column c of A² equals one.",
                ),
                (
                    "a to a",
                    "a→b→a",
                    "1",
                    "Returning along the same edge counts as a walk, even though it repeats a vertex.",
                ),
                (
                    "b to b",
                    "Via a or c",
                    "2",
                    "There are two intermediate vertices. In a simple undirected graph the diagonal of A² gives the degrees.",
                ),
                (
                    "a to b",
                    "No walk",
                    "0",
                    "There is a direct edge, but no walk of exactly two steps. Corresponding walk counts agree under relabeling.",
                ),
            ),
        ),
    ),
    "u03.t02.s1": (
        (
            "能否一笔走完所有边？",
            ("无向图", "非孤立部分", "欧拉走法"),
            "先查所有有边的顶点是否连通。连通时，零个奇度点可闭合，两个奇度点只可由一个走到另一个。",
            (
                ("三角形", "连通，0 个奇点", "闭合", "沿三条边走一圈，恰好回到起点。"),
                ("四点链", "连通，2 个奇点", "开放", "必须从一个端点出发，在另一个端点结束。"),
                (
                    "三叶星形",
                    "连通，4 个奇点",
                    "没有",
                    "中心度为 3，三片叶子的度各为 1，奇点太多。",
                ),
                (
                    "两个分离三角形",
                    "不连通，0 个奇点",
                    "没有",
                    "走完一个三角形之后，无法沿边进入另一个。",
                ),
            ),
        ),
        (
            "Can one trail use every edge?",
            ("Undirected graph", "Nonisolated part", "Euler trail"),
            "First check connectivity among vertices incident to an edge. With connectivity, zero odd degrees allow a circuit and two force the endpoints of an open trail.",
            (
                (
                    "Triangle",
                    "Connected, 0 odd",
                    "Circuit",
                    "Walk around the three edges to return to the starting point.",
                ),
                (
                    "Four-vertex path",
                    "Connected, 2 odd",
                    "Open trail",
                    "The two end vertices must be the start and finish.",
                ),
                (
                    "Three-leaf star",
                    "Connected, 4 odd",
                    "None",
                    "The center has degree three. Each leaf has degree one. A single trail cannot supply all four endpoints.",
                ),
                (
                    "Two disjoint cycles",
                    "Disconnected, 0 odd",
                    "None",
                    "Finishing one cycle leaves no edge by which to reach the other.",
                ),
            ),
        ),
    ),
    "u03.t02.s2": (
        (
            "平面图要把外面也算作一个面吗？",
            ("连通平面画法", "顶点 V 与边 E", "面数 F"),
            "外面也是一个面。对连通平面图，V−E+F=2。简单连通平面图有至少三点时，还满足 E≤3V−6。",
            (
                ("四点树", "V=4，E=3", "1", "没有闭合回路，整张纸剩下一个连通区域。"),
                ("四边形", "V=4，E=4", "2", "补一条边闭合后，分出了内部和外部。"),
                ("再画一条对角线", "V=4，E=5", "3", "新边把内部大面分成两个小面，加上外面共三个。"),
                (
                    "另一条画在外面",
                    "V=4，E=6",
                    "4",
                    "把另一对顶点沿外侧连接可避免交叉。得到四点完全图，恰好达到边数上界。",
                ),
            ),
        ),
        (
            "Does the outside count as a face?",
            ("Connected drawing", "Vertices and edges", "Faces"),
            "The outside is a face. In a connected plane graph V−E+F=2. A simple connected planar graph with at least three vertices satisfies E≤3V−6.",
            (
                (
                    "Tree on four",
                    "V=4, E=3",
                    "1",
                    "With no cycle, the drawing leaves one connected region.",
                ),
                (
                    "Quadrilateral",
                    "V=4, E=4",
                    "2",
                    "Closing a cycle separates an inside from an outside.",
                ),
                (
                    "Add one diagonal",
                    "V=4, E=5",
                    "3",
                    "The new edge divides the inside into two faces. Together with the outside that makes three.",
                ),
                (
                    "Other edge outside",
                    "V=4, E=6",
                    "4",
                    "Route the remaining edge outside to avoid a crossing. The complete graph on four vertices attains the edge bound.",
                ),
            ),
        ),
    ),
    "u03.t02.s3": (
        (
            "经过每个顶点一次能否回到起点？",
            ("候选图", "检验线索", "哈密顿回路"),
            "对 n≥3 的简单图，最小度≥n/2 是 Dirac 充分条件。每对不相邻点的度数和≥n 是 Ore 充分条件。它们都不能用来否定。",
            (
                (
                    "六点环",
                    "最小度 2 小于 3",
                    "有",
                    "沿环走就是回路。达不到充分条件时，还要继续判断。",
                ),
                (
                    "五点完全图",
                    "最小度 4",
                    "有",
                    "满足 Dirac 条件。它本身又是非平面图，可见这两个性质可以同时成立。",
                ),
                (
                    "完全二部图 K₃,₃",
                    "同侧度数和 6",
                    "有",
                    "满足 Ore 条件。它与五点完全图是库拉托夫斯基判据中的两个基本禁图，含其细分图的图非平面。",
                ),
                (
                    "两三角形共一点",
                    "删共点成两块",
                    "无",
                    "若存在这样的回路，删去任一点后还会留下一条连通全部剩余顶点的路径。",
                ),
            ),
        ),
        (
            "Can a cycle visit every vertex once?",
            ("Graph", "Test", "Hamiltonian cycle"),
            "For a simple graph on n≥3 vertices, Dirac requires minimum degree at least n/2. Ore requires every nonadjacent pair to have degree sum at least n. Each condition suffices.",
            (
                (
                    "Cycle on six",
                    "Min degree 2 < 3",
                    "Yes",
                    "Follow the cycle itself. Missing a sufficient condition leaves the question open.",
                ),
                (
                    "Complete on five",
                    "Min degree 4",
                    "Yes",
                    "Dirac applies. This graph is also nonplanar, so the two properties can coexist.",
                ),
                (
                    "K₃,₃",
                    "Same-side sum 6",
                    "Yes",
                    "Ore applies. K₃,₃ and K₅ are the two graphs in Kuratowski’s criterion. A graph containing a subdivision of either is nonplanar.",
                ),
                (
                    "Two triangles meet",
                    "Cut vertex",
                    "No",
                    "Deleting any vertex of a Hamiltonian cycle leaves a path through all other vertices. The shared vertex violates that condition.",
                ),
            ),
        ),
    ),
    "u03.t03.s1": (
        (
            "七个点的森林有几条边？",
            ("连通分量数 k", "每块的点数", "总边数"),
            "一个有 n 个顶点的树有 n−1 条边。对森林的 k 棵树分开相加，每一块都减 1，共得到 n−k。",
            (
                ("1", "7", "6", "连通又无环，这七个点构成一棵树。"),
                ("2", "4 和 3", "5", "第一棵树有 3 条边，第二棵有 2 条。"),
                ("3", "4、2、1", "4", "孤立点也算一棵树，贡献 0 条边。"),
                ("7", "全是孤立点", "0", "没有边时每个点单独构成一个连通分量。"),
            ),
        ),
        (
            "How many edges can a forest on seven vertices have?",
            ("Components k", "Sizes", "Total edges"),
            "Each tree with n vertices has n−1 edges. Summing over the k trees in a forest subtracts one per component, leaving n−k edges.",
            (
                ("1", "7", "6", "Connected and acyclic, the seven vertices form one tree."),
                (
                    "2",
                    "4 and 3",
                    "5",
                    "The first tree contributes three edges and the second contributes two.",
                ),
                (
                    "3",
                    "4, 2, 1",
                    "4",
                    "The isolated vertex is a one-vertex tree contributing zero edges.",
                ),
                (
                    "7",
                    "All singletons",
                    "0",
                    "With no edges, each vertex forms its own connected component.",
                ),
            ),
        ),
    ),
    "u03.t03.s2": (
        (
            "怎样给常用符号分配短编码？",
            ("当前权重", "合并最小两项", "累计合并代价"),
            "权重为 2、3、6、9。每次合并都让对应的叶子多走一层，合并代价之和就是带权路径长度。",
            (
                ("2, 3, 6, 9", "2+3=5", "5", "先把最轻的两个叶子变成同一子树。"),
                ("5, 6, 9", "5+6=11", "16", "权重 2 和 3 的叶子又深了一层，6 的叶子也加入。"),
                (
                    "9, 11",
                    "9+11=20",
                    "36",
                    "依权重 9、6、2、3 可赋码 0、10、110、111。没有一个码是另一个的前缀，代价为 9+12+6+9=36。",
                ),
            ),
        ),
        (
            "Which symbols get shorter codes?",
            ("Current weights", "Merge smallest", "Cumulative cost"),
            "Start with weights 2, 3, 6 and 9. Every merge puts its leaves one level deeper. The sum of the merge costs is the weighted path length.",
            (
                (
                    "2, 3, 6, 9",
                    "2+3=5",
                    "5",
                    "Combine the two lightest leaves into a single subtree.",
                ),
                (
                    "5, 6, 9",
                    "5+6=11",
                    "16",
                    "The leaves of weights 2 and 3 gain another level and join the leaf of weight 6.",
                ),
                (
                    "9, 11",
                    "9+11=20",
                    "36",
                    "Assign 0, 10, 110, 111 to weights 9, 6, 2, 3. No code is a prefix of another. The cost is 9+12+6+9=36.",
                ),
            ),
        ),
    ),
    "u03.t03.s3": (
        (
            "最轻的边一定要选吗？",
            ("按权重检查边", "加入后的情况", "生成树代价"),
            "四点图只有 AB、BC、AC、CD 四条边，权重依次为 1、2、3、4。Kruskal 只接纳连接不同分量的边。Prim 则从已连点集选最轻的跨割边。",
            (
                ("AB，权重 1", "连接 A、B", "1", "两个点原本分开，选入这条边。"),
                (
                    "BC，权重 2",
                    "接入 C",
                    "3",
                    "从 A 开始做 Prim，此时也会选 BC，跨割的另一条 AC 较重。",
                ),
                (
                    "AC，权重 3",
                    "形成环，跳过",
                    "3",
                    "A 和 C 已由 A—B—C 连通，加入这条边会构成一个环。",
                ),
                (
                    "CD，权重 4",
                    "接入 D，完成",
                    "7",
                    "得到链 A—B—C—D。度数和是 6，内部两点各占 2，剩下两个度为 1 的叶子。",
                ),
            ),
        ),
        (
            "Do we always take the next lightest edge?",
            ("Edge in order", "Effect", "Tree cost so far"),
            "The only edges are AB, BC, AC and CD with weights 1, 2, 3 and 4. Kruskal joins different components. Prim adds a lightest edge crossing from the growing tree to an outside vertex.",
            (
                (
                    "AB, weight 1",
                    "Join A and B",
                    "1",
                    "The two vertices are separate, so accept the edge.",
                ),
                (
                    "BC, weight 2",
                    "Bring in C",
                    "3",
                    "Prim starting at A also chooses BC here. The alternative crossing edge AC is heavier.",
                ),
                (
                    "AC, weight 3",
                    "Cycle, skip",
                    "3",
                    "The path A—B—C already connects A and C. Adding AC would create a cycle.",
                ),
                (
                    "CD, weight 4",
                    "Add D, done",
                    "7",
                    "The result is the path A—B—C—D. Its degrees sum to six. Two internal vertices contribute four, leaving two leaves.",
                ),
            ),
        ),
    ),
    "u04.t01.s1": (
        (
            "四本书怎么选？",
            ("任务", "计算", "结果"),
            "先分清两个问题。做完一件事需要几步？把选出的两个对象交换位置，是否算新结果？",
            (
                (
                    "四本书中选一本",
                    "2+2",
                    "4",
                    "这里指从两本小说和两本诗集共四本中选一本。两类互斥，把种数相加。",
                ),
                ("每类各一本", "2×2", "4", "选了小说还要选诗集，每个第一步选择都有两种延续。"),
                (
                    "选两本排先后",
                    "4×3",
                    "12",
                    "第一本有四选，第二本有三选。同一对书可以排成两种顺序。",
                ),
                ("任选两本带走", "4×3÷2", "6", "同一对书放入书包的顺序不重要，除以重复计算的 2。"),
            ),
        ),
        (
            "How can we choose from four books?",
            ("Task", "Calculation", "Count"),
            "First identify the required stages. Then ask whether reversing the two chosen books creates a different outcome.",
            (
                (
                    "One of either kind",
                    "2+2",
                    "4",
                    "Choose one book from two novels and two poetry books. The disjoint categories add.",
                ),
                (
                    "One of each",
                    "2×2",
                    "4",
                    "Every choice of a novel is followed by two choices of a poetry book.",
                ),
                (
                    "Two in order",
                    "4×3",
                    "12",
                    "There are four first choices and three second choices. Each pair occurs in two orders.",
                ),
                (
                    "Take any two",
                    "4×3÷2",
                    "6",
                    "Order in a bag makes no difference, so divide by the two orders counted for each pair.",
                ),
            ),
        ),
    ),
    "u04.t01.s2": (
        (
            "五颗糖分给三个孩子",
            ("每人限制", "可自由分的糖", "分法数"),
            "糖相同，三个孩子不同。两块隔板把糖分成三段，相邻的隔板代表中间那段没有糖。",
            (
                (
                    "都能分到零颗",
                    "5",
                    "C(7,2)=21",
                    "把五颗糖与两块隔板排成七个位置，任选两个放隔板。",
                ),
                ("每人至少一颗", "2", "C(4,2)=6", "先给每人一颗，再把剩下两颗任意分配。"),
                (
                    "第一人至少三颗",
                    "2",
                    "C(4,2)=6",
                    "第一人预留三颗，其余两人没有下限。剩下的问题与上一行相同。",
                ),
                ("每人至少两颗", "不够分", "0", "先满足最低数量就需要六颗，所以不能直接套组合数。"),
            ),
        ),
        (
            "Five identical sweets for three children",
            ("Minimums", "Sweets left", "Distributions"),
            "The sweets are identical and the children distinct. Two dividers separate three shares. Adjacent dividers represent an empty middle share.",
            (
                (
                    "Zero allowed",
                    "5",
                    "C(7,2)=21",
                    "Five sweets and two dividers occupy seven positions. Choose two positions for the dividers.",
                ),
                (
                    "At least one each",
                    "2",
                    "C(4,2)=6",
                    "Give each child one sweet first. Distribute the remaining two without restrictions.",
                ),
                (
                    "First gets ≥3",
                    "2",
                    "C(4,2)=6",
                    "Reserve three for the first child. The remaining two give exactly the same counting problem as the previous row.",
                ),
                (
                    "At least two each",
                    "Short by one",
                    "0",
                    "The minimum allocation alone would need six sweets, so no distribution is possible.",
                ),
            ),
        ),
    ),
    "u04.t01.s3": (
        (
            "AABBC 有多少种排法？",
            ("按最后一个字母分", "前四位的排法", "种数"),
            "相同字母交换不产生新排列。三行相加得 30，与 5!÷(2!×2!) 一致。按是否包含某个指定对象分类，同样能得到帕斯卡恒等式。",
            (
                ("最后是 A", "ABBC", "4!÷2!=12", "这里只剩下两个相同的 B，要除以 2!。"),
                ("最后是 B", "AABC", "4!÷2!=12", "交换两个 A 不产生新排法，另外两个字母不同。"),
                (
                    "最后是 C",
                    "AABB",
                    "4!÷(2!×2!)=6",
                    "在四个位置中选两个放 A。若第一位为 A 有 3 种，否则也有 3 种，即 C(4,2)=C(3,1)+C(3,2)。",
                ),
            ),
        ),
        (
            "How many arrangements of AABBC?",
            ("Last letter", "First four places", "Count"),
            "Swapping identical letters does not change an arrangement. The three counts sum to 30, equal to 5!÷(2!×2!). Splitting by inclusion of a chosen item gives Pascal’s identity.",
            (
                (
                    "Ends in A",
                    "ABBC",
                    "4!÷2!=12",
                    "Only B repeats in the remaining letters, so divide by 2!.",
                ),
                (
                    "Ends in B",
                    "AABC",
                    "4!÷2!=12",
                    "Swapping the two copies of A changes nothing. The other two letters are distinct.",
                ),
                (
                    "Ends in C",
                    "AABB",
                    "4!÷(2!×2!)=6",
                    "Choose two of four positions for A. Including or excluding the first position gives C(4,2)=C(3,1)+C(3,2).",
                ),
            ),
        ),
    ),
    "u04.t02.s1": (
        (
            "1 到 30 中，有几个数能被 2、3 或 5 整除？",
            ("容斥步骤", "这一步的数量", "累计数"),
            "一个数若同时属于三个集合，就会经历计入 3 次、减掉 3 次、再补回 1 次，最后只算一次。",
            (
                (
                    "先加三个集合",
                    "15+10+6",
                    "31",
                    "30 既是 2 的倍数，也是 3 和 5 的倍数，现在被数了三次。",
                ),
                (
                    "减去两两交集",
                    "−5−3−2",
                    "21",
                    "分别数 6、10、15 的倍数。此时 30 恰好被全部扣除。",
                ),
                ("加回三重交集", "+1", "22", "三者的最小公倍数是 30，在范围内只有它自己。"),
            ),
        ),
        (
            "How many numbers from 1 to 30 are divisible by 2, 3 or 5?",
            ("Inclusion–exclusion", "Change", "Running count"),
            "A number in all three sets is counted three times, removed three times and restored once, so it contributes exactly one.",
            (
                (
                    "Add single sets",
                    "15+10+6",
                    "31",
                    "The number 30 is a multiple of all three divisors and has been counted three times.",
                ),
                (
                    "Remove pair overlaps",
                    "−5−3−2",
                    "21",
                    "Subtract the multiples of 6, 10 and 15. This removes every copy of 30.",
                ),
                (
                    "Add triple overlap",
                    "+1",
                    "22",
                    "The least common multiple is 30. The only positive multiple in the range is 30 itself.",
                ),
            ),
        ),
    ),
    "u04.t02.s2": (
        (
            "三个抽屉中至少有一个装了多少颗球？",
            ("总球数 N", "最均匀的摆法", "必能保证的下界"),
            "若每个抽屉都至多装 m 颗，一共至多 3m 颗。最均匀的摆法同时说明，这个保证不能再提高。",
            (
                ("6", "2, 2, 2", "2", "如果每个抽屉只装一颗，最多放三颗。均分说明无法保证有三颗。"),
                ("7", "3, 2, 2", "3", "每个抽屉放两颗之后还多一颗，必有一个抽屉达到三颗。"),
                ("9", "3, 3, 3", "3", "正好整除时，平均值就是最好的保证。"),
                (
                    "10",
                    "4, 3, 3",
                    "4",
                    "10÷3 向上取整是 4。要保证至少一个抽屉达到四颗，十颗刚好够。",
                ),
            ),
        ),
        (
            "How full must the fullest of three drawers be?",
            ("Total balls", "Balanced example", "Guaranteed at least"),
            "With at most m balls per drawer, the total cannot exceed 3m. A balanced placement shows the strongest possible guarantee.",
            (
                (
                    "6",
                    "2, 2, 2",
                    "2",
                    "One per drawer would fit only three balls. The balanced example shows that three in one drawer cannot be guaranteed.",
                ),
                (
                    "7",
                    "3, 2, 2",
                    "3",
                    "Two in each leaves one ball over. Some drawer must contain at least three.",
                ),
                (
                    "9",
                    "3, 3, 3",
                    "3",
                    "With exact division, the average is the strongest guaranteed lower bound.",
                ),
                (
                    "10",
                    "4, 3, 3",
                    "4",
                    "Rounding 10÷3 upward gives four. Ten is the minimum total that forces a drawer of four.",
                ),
            ),
        ),
    ),
    "u04.t02.s3": (
        (
            "信封全装错有几种可能？",
            ("信件数", "递推计算", "错排数"),
            "先选第 1 封信误入的信封 j。若信 j 与它互换，余下 n−2 封错排，否则把两者连成一步，归约为 n−1 封错排。",
            (
                (
                    "1",
                    "无处放错",
                    "0",
                    "只有一个信封，唯一的信必然放对。约定没有信时有一种空排法。",
                ),
                ("2", "1×(0+1)", "1", "只能把两封信互换。"),
                ("3", "2×(1+0)", "2", "第 1 封信有两个错误位置，剩下的去向随之确定。"),
                ("4", "3×(2+1)", "9", "用容斥复核，24−24+12−4+1=9。"),
            ),
        ),
        (
            "How many ways can every letter miss its envelope?",
            ("Letters", "Recurrence", "Derangements"),
            "Choose envelope j for letter 1. A swap with letter j leaves n−2 letters. Otherwise contracting the link leaves a derangement of n−1 items.",
            (
                (
                    "1",
                    "No wrong envelope",
                    "0",
                    "The only letter must be placed correctly. For the recurrence, the empty arrangement counts as one.",
                ),
                ("2", "1×(0+1)", "1", "The only option is to swap the two letters."),
                (
                    "3",
                    "2×(1+0)",
                    "2",
                    "There are two wrong destinations for the first letter. Each determines the rest.",
                ),
                ("4", "3×(2+1)", "9", "Inclusion–exclusion confirms the count, 24−24+12−4+1=9."),
            ),
        ),
    ),
    "u04.t03.s1": (
        (
            "两个不同特征根如何组合？",
            ("代入位置", "得到的方程", "得到什么"),
            "取 a₀=2，a₁=5，aₙ=5aₙ₋₁−6aₙ₋₂。先找根，再用两个初值分别约束两个待定系数。",
            (
                ("求根", "r²−5r+6=0", "2 和 3", "特征多项式分解为 (r−2)(r−3)。通解是 A·2ⁿ+B·3ⁿ。"),
                ("取 n=0", "A+B=2", "B=2−A", "两个零次幂都等于 1，这一步只得到系数的和。"),
                ("取 n=1", "2A+3B=5", "A=B=1", "代入 B=2−A 后，2A+6−3A=5，所以 A=1，B=1。"),
                ("核对 n=2", "4+9=13", "递推也得 13", "由初值直接算，5×5−6×2=13，与通项相符。"),
            ),
        ),
        (
            "How do two distinct roots combine?",
            ("Substitute", "Equation", "Result"),
            "Take a₀=2, a₁=5 and aₙ=5aₙ₋₁−6aₙ₋₂. Find the roots first, then use both initial values to determine the coefficients.",
            (
                (
                    "Find the roots",
                    "r²−5r+6=0",
                    "2 and 3",
                    "The characteristic polynomial factors as (r−2)(r−3). Write the solution as A·2ⁿ+B·3ⁿ.",
                ),
                (
                    "Set n=0",
                    "A+B=2",
                    "B=2−A",
                    "Both zeroth powers equal one, so this determines only the sum of the coefficients.",
                ),
                (
                    "Set n=1",
                    "2A+3B=5",
                    "A=B=1",
                    "Substituting B=2−A gives 2A+6−3A=5, hence A=1 and B=1.",
                ),
                (
                    "Check n=2",
                    "4+9=13",
                    "Recursion gives 13",
                    "From the data, 5×5−6×2=13, agreeing with the formula.",
                ),
            ),
        ),
    ),
    "u04.t03.s2": (
        (
            "重根时为什么要再乘 n？",
            ("观察步骤", "等式", "结论"),
            "取 a₀=1，a₁=6，aₙ=4aₙ₋₁−4aₙ₋₂。把同一个指数项写两遍仍然只有一个自由系数。",
            (
                (
                    "特征方程",
                    "(r−2)²=0",
                    "重根 2",
                    "第二个独立的解取 n·2ⁿ，因此通项写成 (A+Bn)·2ⁿ。",
                ),
                ("取 n=0", "A=1", "常数项确定", "n=0 时第二项消失，初值直接给出 A。"),
                ("取 n=1", "2(1+B)=6", "B=2", "若只有 A·2ⁿ，这里只能得到 2，无法满足初值 6。"),
                ("核对 n=2", "(1+4)×4=20", "递推也得 20", "由递推得到 4×6−4×1=20。"),
            ),
        ),
        (
            "Why does a repeated root need the factor n?",
            ("Step", "Equation", "Conclusion"),
            "Take a₀=1, a₁=6 and aₙ=4aₙ₋₁−4aₙ₋₂. Writing the same exponential twice still leaves only one independent coefficient.",
            (
                (
                    "Characteristic eq.",
                    "(r−2)²=0",
                    "Double root 2",
                    "The second independent solution is n·2ⁿ. Write aₙ=(A+Bn)·2ⁿ.",
                ),
                (
                    "Set n=0",
                    "A=1",
                    "Constant fixed",
                    "The term containing n vanishes here, so the initial value gives A directly.",
                ),
                (
                    "Set n=1",
                    "2(1+B)=6",
                    "B=2",
                    "Using A·2ⁿ alone would give 2 here, missing the required value 6.",
                ),
                (
                    "Check n=2",
                    "(1+4)×4=20",
                    "Recursion gives 20",
                    "The recurrence gives 4×6−4×1=20.",
                ),
            ),
        ),
    ),
    "u04.t03.s3": (
        (
            "母函数里哪个系数是答案？",
            ("两类物品共取 3 件", "相应项", "贡献"),
            "甲只能取 0、1、2 件，乙可取任意非负件数。把 (1+x+x²) 与 1/(1−x) 相乘，看 x³ 的系数。",
            (
                ("甲 0 件，乙 3 件", "1×x³", "1", "甲取零件对应常数项，乙贡献全部次数。"),
                ("甲 1 件，乙 2 件", "x×x²", "1", "相乘时指数相加，1+2=3。"),
                ("甲 2 件，乙 1 件", "x²×x", "1", "甲已经达到上限，不能再取第 3 件。"),
                (
                    "三项相加",
                    "x³ 的系数",
                    "3 种",
                    "更一般地，取 n 件的系数是 min(n,2)+1。展开式从常数项开始为 1、2、3、3、3……",
                ),
            ),
        ),
        (
            "Which coefficient counts selections?",
            ("Three items total", "Product term", "Contribution"),
            "Take 0, 1 or 2 items of type A and any nonnegative number of type B. Multiply (1+x+x²) by 1/(1−x) and read the coefficient of x³.",
            (
                (
                    "0 of A, 3 of B",
                    "1×x³",
                    "1",
                    "Choosing zero of A selects the constant term. B supplies the entire exponent.",
                ),
                ("1 of A, 2 of B", "x×x²", "1", "Exponents add when multiplying, and 1+2=3."),
                (
                    "2 of A, 1 of B",
                    "x²×x",
                    "1",
                    "A has reached its upper limit. Selecting a third item of type A is impossible.",
                ),
                (
                    "Sum the terms",
                    "Coefficient of x³",
                    "3 ways",
                    "For n total items the coefficient is min(n,2)+1. Starting at degree zero, the coefficients are 1, 2, 3, 3, 3 and so on.",
                ),
            ),
        ),
    ),
}
