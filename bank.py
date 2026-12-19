"""手工编写的小型课程图。每行依次为名称、学段、先修、检索词、例题、答案、变式、变式答案、英文检索词。"""

DATA = {
    "数学": """
一元一次方程|初||解方程 移项 未知数 等式|解方程 2x+3=9。|x=3|解方程 2x+1={odd}。|x={n}|linear equation
因式分解|初|一元一次方程|分解因式 平方差 提公因式|分解因式 x²−9。|(x−3)(x+3)|用平方差公式分解 x²−{sq}。|(x−{n})(x+{n})|factorization
函数与定义域|高|一元一次方程|函数值 定义域 自变量 f(x) 分母|求 f(x)=1/(x−2) 的定义域。|全体实数去掉 2|求函数 y=1/(x+{n}) 的定义域。|实数 x≠−{n}|domain of function
三角函数|高|函数与定义域|正弦 余弦 sin cos tan 弧度|求 sin(π/6)。|1/2|求 {n}cos(π/3)。|{n}/2|trigonometry
等差数列|高|一元一次方程|公差 首项 通项 数列|首项为 2、公差为 3 的等差数列第 5 项是多少？|2+4×3=14|等差数列首项为 {n}，公差为 2，求第 4 项。|{plus6}|arithmetic progression
古典概率|高||随机 等可能 样本空间 概率 骰子|均匀骰子掷一次，偶数点的概率是多少？|3/6=1/2|袋中有 {n} 个红球和 {n} 个白球，随机取一个，红球概率是多少？|1/2|probability
向量点积|高||数量积 内积 向量 垂直 点乘|求向量 (1,2) 与 (3,4) 的点积。|1×3+2×4=11|求向量 ({n},1) 与 (2,1) 的数量积。|{odd}|dot product
函数极限|大|函数与定义域 因式分解|趋于 极限 lim 无穷小 连续|求极限 lim(x→2) (x²−4)/(x−2)。|约去 x−2 后得到 x+2，极限为 4。|求极限 lim(x→{n}) (x²−{sq})/(x−{n})。|约去公因式后代入，得 {twice}。|limit
幂函数求导|大|函数极限|导数 求导 幂函数 导函数 切线 斜率 微分|求函数 y=x³ 的导数。|y′=3x²|求 y={n}x² 的导数。|y′={twice}x|power rule derivative
复合函数求导|大|幂函数求导 函数与定义域|链式法则 复合函数 外层 内层 求导 导数|用链式法则求 y=(2x+1)³ 的导数。|外层求导再乘内层导数 2，得 6(2x+1)²。|求复合函数 y=({n}x+1)² 的导数。|y′={twice}({n}x+1)|chain rule
函数极值|大|幂函数求导|驻点 极大值 极小值 单调 最值 极值|求 f(x)=x²−4x 的极小值。|x=2 时取极小值 −4。|求 f(x)=x²−{twice}x 的极小值。|配方得 (x−{n})²−{sq}，极小值为 −{sq}。|local minimum
不定积分|大|幂函数求导|原函数 积分常数 不定积分 ∫ 积分|求不定积分 ∫2x dx。|x²+C|求不定积分 ∫{twice}x dx。|{n}x²+C|indefinite integral
定积分|大|不定积分 函数极限|定积分 面积 上限 下限 牛顿莱布尼茨 ∫|求 0 到 2 上 x 的定积分。|[x²/2]₀²=2|计算 0 到 {n} 上 2x 的定积分。|上限平方减下限平方，得 {sq}。|definite integral
偏导数|大|幂函数求导|多元函数 偏导 ∂ 梯度|z=x²y+y³，求对 x 的偏导数。|固定 y，得 2xy。|z={n}x²y，求 ∂z/∂x。|{twice}xy|partial derivative
二阶行列式|大|一元一次方程|行列式 det 对角线|求矩阵 [[1,2],[3,4]] 的行列式。|1×4−2×3=−2|求矩阵 [[{n},1],[1,{n}]] 的行列式。|{sq}−1={less}|determinant
矩阵乘法|大|向量点积|矩阵乘积 行乘列 矩阵相乘 AB|行矩阵 [2,3] 乘列矩阵 [1,2]ᵀ，求矩阵乘积。|[8]|行矩阵 [{n},1] 乘列矩阵 [{n},0]ᵀ，求乘积。|[{sq}]|matrix multiplication
逆矩阵|大|二阶行列式 矩阵乘法|可逆 逆矩阵 奇异 求逆|求对角矩阵 diag(2,4) 的逆矩阵。|diag(1/2,1/4)|求 diag({n},1) 的逆矩阵。|diag(1/{n},1)|inverse matrix
特征值|大|二阶行列式 矩阵乘法|特征方程 λ 特征向量 特征值|求矩阵 [[2,1],[0,3]] 的特征值。|上三角矩阵的特征值为 2 和 3。|求矩阵 [[{n},2],[0,1]] 的特征值。|{n} 和 1|eigenvalues
条件概率|大|古典概率|独立事件 条件概率 P(A|P(A)=0.5，P(A∩B)=0.2，求条件概率 P(B｜A)。|0.2/0.5=0.4|已知 A 发生的 {twice} 个等可能结果中，有 {n} 个也发生 B。求 P(B｜A)。|{n}/{twice}=1/2|conditional probability
贝叶斯公式|大|条件概率|先验 后验 贝叶斯 全概率|P(A)=0.2，P(B｜A)=0.5，P(B)=0.25，用贝叶斯公式求 P(A｜B)。|0.2×0.5/0.25=0.4|P(A)=1/{n}，P(B｜A)=1/2，P(B)=1/2，求后验概率 P(A｜B)。|由贝叶斯公式得 1/{n}。|Bayes theorem
""",
    "物理": """
平均速度|初||路程 位移 时间 平均速度 运动|物体向东位移 30 m，用时 5 s，求平均速度。|向东 6 m/s|物体向东位移 {twice} m，用时 2 s，求平均速度。|向东 {n} m/s|average velocity
密度|初||体积 质量 密度|质量 100 g、体积 20 cm³ 的物体密度是多少？|5 g/cm³|物体质量 {twice} g，体积 2 cm³，求密度。|{n} g/cm³|density
欧姆定律|初||电流 电压 电阻 欧姆 U=IR|电阻 3 Ω，两端电压 12 V，求电流。|I=U/R=4 A|电阻 2 Ω，两端电压 {twice} V，求电流。|{n} A|Ohm law
加速度|高|平均速度|速度变化 匀加速 初速度 末速度 加速度|速度从 0 增至 12 m/s，用时 3 s，求平均加速度大小。|4 m/s²|物体由静止沿直线匀加速，2 s 后速度 {twice} m/s，求加速度大小。|{n} m/s²|acceleration
牛顿第二定律|高|加速度|合力 受力分析 牛顿第二定律 F=ma 质量 加速度|质量 2 kg 的物体受合力 10 N，求加速度大小。|a=F/m=5 m/s²|质量 2 kg 的物体受合力 {twice} N，求加速度大小。|{n} m/s²|Newton second law
功与动能|高|牛顿第二定律|动能定理 做功 合外力 功 动能|质量 2 kg 的小球速率为 3 m/s，求动能。|mv²/2=9 J|质量 2 kg 的小球速率为 {n} m/s，求动能。|{sq} J|kinetic energy
向心力|高|牛顿第二定律|圆周运动 半径 向心力 向心加速度|1 kg 小球以 4 m/s 速率做半径 2 m 的圆周运动，求向心力大小。|mv²/r=8 N|2 kg 小球以 {n} m/s 速率做半径 2 m 的圆周运动，求向心力大小。|{sq} N|centripetal force
电场强度|高|牛顿第二定律|电场力 点电荷 场强 电场强度|2 μC 正电荷受 6 μN 电场力，求场强大小。|E=F/q=3 N/C|2 μC 正电荷受 {twice} μN 电场力，求场强大小。|{n} N/C|electric field
冲量与动量|大|牛顿第二定律 平均速度|动量定理 冲量 动量变化|恒力 5 N 作用 3 s，求冲量大小。|15 N·s|恒定合力 {n} N 作用 2 s，求动量变化量大小。|{twice} kg·m/s|impulse
转动惯量|大|向心力|刚体 转动惯量 质点 转轴|质量 2 kg 的质点离轴 3 m，求转动惯量。|mr²=18 kg·m²|质量 1 kg 的质点离轴 {n} m，求转动惯量。|{sq} kg·m²|moment of inertia
转动定律|大|转动惯量 牛顿第二定律|合力矩 角加速度 转动定律|刚体转动惯量 2 kg·m²，合力矩 8 N·m，求角加速度大小。|α=M/I=4 rad/s²|刚体绕定轴的转动惯量为 2 kg·m²，合力矩 {twice} N·m，求角加速度大小。|{n} rad/s²|angular acceleration
简谐振动|大|牛顿第二定律|振子 弹簧 角频率 简谐振动 劲度系数|弹簧振子质量 1 kg，劲度系数 16 N/m，求角频率。|ω=√(k/m)=4 rad/s|简谐振子质量 1 kg，弹簧劲度系数 {sq} N/m，求角频率。|{n} rad/s|harmonic oscillator
波动方程|大|简谐振动 平均速度|机械波 波速 频率 波长 平面波|机械波频率 5 Hz，波长 3 m，求波速。|15 m/s|平面波频率 {n} Hz，波长 2 m，求波速。|{twice} m/s|wave speed
高斯定律|大|电场强度|电通量 高斯面 高斯定律 闭合曲面|真空闭合曲面包围净电荷 Q，求向外电通量。|Q/ε₀|真空高斯面内有 {n} 个电荷量均为 q 的点电荷，无其他内电荷，求向外电通量。|{n}q/ε₀|Gauss law
电容与储能|大|电场强度 欧姆定律|电容器 储能 电容 电势差|2 μF 电容器两端电压为 3 V，求储能。|CU²/2=9 μJ|2 μF 电容器两端电压为 {n} V，求储能。|{sq} μJ|capacitor energy
热力学第一定律|大|功与动能|内能 热量 吸热 对外做功 热力学|气体吸热 80 J，对外做功 30 J，求内能变化。|ΔU=Q−W=50 J|气体吸热 {twice} J，对外做功 {n} J，求内能变化。|增加 {n} J|first law thermodynamics
""",
}
WRONG = {"复合函数求导", "定积分", "特征值", "简谐振动", "转动定律", "电容与储能"}


def rows(subject):
    for line in DATA[subject].strip().splitlines():
        name, stage, parents, keys, question, answer, template, solution, term = (
            line.split("|")
        )
        yield {
            "name": name,
            "stage": {"初": "初中", "高": "高中", "大": "大学"}[stage],
            "parents": {p: 0.95 - i * 0.15 for i, p in enumerate(parents.split())},
            "keys": keys,
            "question": question,
            "answer": answer,
            "template": template,
            "solution": solution,
            "term": term,
        }


def variant(node, n):
    args = {
        "n": n,
        "twice": n * 2,
        "odd": n * 2 + 1,
        "sq": n * n,
        "less": n * n - 1,
        "plus6": n + 6,
    }
    return node["template"].format(**args), node["solution"].format(**args)
