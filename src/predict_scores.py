from __future__ import annotations

import csv
import math
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "outputs"
REPORT_DIR = ROOT / "reports"

FIXTURES_PATH = DATA_DIR / "fixtures_2026_group_stage.csv"
RATINGS_PATH = DATA_DIR / "team_ratings.csv"
PREDICTIONS_PATH = OUTPUT_DIR / "predictions_group_stage.csv"
REPORT_PATH = REPORT_DIR / "2026_worldcup_score_predictions.md"


HOST_ADVANTAGE = 60.0
HOME_BASE_GOALS = 1.18
AWAY_BASE_GOALS = 1.04
RATING_SCALE = 650.0
MAX_GOALS = 7


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, object]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def is_host_venue(team: str, venue: str) -> bool:
    if team == "Mexico":
        return any(place in venue for place in ["Mexico City", "Guadalajara", "Monterrey"])
    if team == "USA":
        return any(
            place in venue
            for place in [
                "Los Angeles",
                "Seattle",
                "New York",
                "New Jersey",
                "Philadelphia",
                "Boston",
                "Houston",
                "Dallas",
                "Miami",
                "Kansas",
                "San Francisco",
            ]
        )
    if team == "Canada":
        return any(place in venue for place in ["Toronto", "Vancouver", "BC Place"])
    return False


def host_advantage(team: str, venue: str) -> float:
    return HOST_ADVANTAGE if is_host_venue(team, venue) else 0.0


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def eased_rating_difference(raw_difference: float) -> float:
    sign = 1.0 if raw_difference >= 0 else -1.0
    magnitude = abs(raw_difference)
    eased = min(magnitude, 360.0 + max(0.0, magnitude - 360.0) * 0.55)
    return sign * eased


def poisson_probability(expected_goals: float, goals: int) -> float:
    return math.exp(-expected_goals) * (expected_goals**goals) / math.factorial(goals)


def expected_goals(
    team: str,
    opponent: str,
    venue: str,
    ratings: dict[str, dict[str, float]],
    base_goals: float,
) -> float:
    team_rating = ratings[team]["model_rating"]
    opponent_rating = ratings[opponent]["model_rating"]
    raw_difference = (
        team_rating
        - opponent_rating
        + host_advantage(team, venue)
        - host_advantage(opponent, venue)
    )
    rating_difference = eased_rating_difference(raw_difference)
    return clamp(base_goals * math.exp(rating_difference / RATING_SCALE), 0.22, 3.35)


def predict_match(
    fixture: dict[str, str],
    ratings: dict[str, dict[str, float]],
) -> dict[str, object]:
    home = fixture["home"]
    away = fixture["away"]
    venue = fixture["venue"]
    home_xg = expected_goals(home, away, venue, ratings, HOME_BASE_GOALS)
    away_xg = expected_goals(away, home, venue, ratings, AWAY_BASE_GOALS)

    score_rows: list[dict[str, object]] = []
    matrix_total = 0.0
    for home_goals in range(MAX_GOALS + 1):
        for away_goals in range(MAX_GOALS + 1):
            probability = poisson_probability(home_xg, home_goals) * poisson_probability(
                away_xg, away_goals
            )
            matrix_total += probability
            score_rows.append(
                {
                    "score": f"{home_goals}-{away_goals}",
                    "home_goals": home_goals,
                    "away_goals": away_goals,
                    "probability": probability,
                }
            )

    home_win = 0.0
    draw = 0.0
    away_win = 0.0
    for row in score_rows:
        row["probability"] = float(row["probability"]) / matrix_total
        if int(row["home_goals"]) > int(row["away_goals"]):
            home_win += float(row["probability"])
        elif int(row["home_goals"]) == int(row["away_goals"]):
            draw += float(row["probability"])
        else:
            away_win += float(row["probability"])

    score_rows.sort(key=lambda row: float(row["probability"]), reverse=True)
    top_scores = [
        f"{row['score']}:{float(row['probability']) * 100:.1f}%"
        for row in score_rows[:3]
    ]

    return {
        **fixture,
        "predicted_score": score_rows[0]["score"],
        "home_xg": round(home_xg, 2),
        "away_xg": round(away_xg, 2),
        "home_win_pct": round(home_win * 100, 1),
        "draw_pct": round(draw * 100, 1),
        "away_win_pct": round(away_win * 100, 1),
        "top_scores": "|".join(top_scores),
    }


def load_ratings() -> dict[str, dict[str, float]]:
    rows = read_csv(RATINGS_PATH)
    ratings: dict[str, dict[str, float]] = {}
    for row in rows:
        ratings[row["team"]] = {
            "rank": float(row["fifa_rank"]),
            "model_rating": float(row["model_rating"]),
        }
    return ratings


def build_group_summary(
    fixtures: list[dict[str, str]], ratings: dict[str, dict[str, float]]
) -> list[dict[str, object]]:
    groups: dict[str, set[str]] = defaultdict(set)
    for fixture in fixtures:
        groups[fixture["group"]].add(fixture["home"])
        groups[fixture["group"]].add(fixture["away"])

    summary = []
    for group in sorted(groups):
        teams = sorted(
            groups[group],
            key=lambda team: ratings[team]["model_rating"],
            reverse=True,
        )
        avg_rank = sum(ratings[team]["rank"] for team in teams) / len(teams)
        summary.append(
            {
                "group": group,
                "favorite": teams[0],
                "teams": teams,
                "avg_rank": round(avg_rank, 1),
            }
        )
    return summary


def confidence_label(row: dict[str, object]) -> str:
    max_outcome = max(
        float(row["home_win_pct"]),
        float(row["draw_pct"]),
        float(row["away_win_pct"]),
    )
    if max_outcome >= 65:
        return "强倾向"
    if max_outcome >= 52:
        return "中倾向"
    return "开放局"


def make_report(
    fixtures: list[dict[str, str]],
    predictions: list[dict[str, object]],
    ratings: dict[str, dict[str, float]],
) -> str:
    group_summary = build_group_summary(fixtures, ratings)
    confident = sorted(
        predictions,
        key=lambda row: max(
            float(row["home_win_pct"]),
            float(row["draw_pct"]),
            float(row["away_win_pct"]),
        ),
        reverse=True,
    )[:8]
    open_matches = sorted(
        predictions,
        key=lambda row: max(
            float(row["home_win_pct"]),
            float(row["draw_pct"]),
            float(row["away_win_pct"]),
        ),
    )[:8]

    lines: list[str] = []
    lines.append("# 2026 世界杯小组赛单场比分预测报告")
    lines.append("")
    lines.append("生成日期：2026-06-08")
    lines.append("")
    lines.append("## 结论摘要")
    lines.append("")
    lines.append(
        "这版报告覆盖 2026 世界杯小组赛 72 场比赛，目标是给出最可能比分、胜平负概率、双方预期进球和候选比分分布。模型是可解释的 Poisson 比分模型，强度输入来自球队排名积分，额外加入东道主比赛地点优势。"
    )
    lines.append("")
    lines.append(
        "整体看，法国、西班牙、阿根廷、英格兰、葡萄牙、巴西、荷兰、摩洛哥、比利时和德国仍处在模型强队层；但小组赛中很多最可能比分集中在 1-0、1-1、0-1，说明单场比分本身不确定性很高。"
    )
    lines.append("")
    lines.append("## 数据与口径")
    lines.append("")
    lines.append(
        "- 赛程口径：小组赛 72 场，时间统一为 ET；零点开球会落在 ET 日期的下一天。"
    )
    lines.append(
        "- 球队强度：`data/team_ratings.csv` 中的 `model_rating`，以 FIFA 排名积分风格记录。"
    )
    lines.append(
        "- 场地修正：墨西哥、美国、加拿大在本国比赛时获得主办地优势。"
    )
    lines.append(
        "- 更新建议：下一次官方排名、伤病、预计首发、热身赛结果出来后，应重新运行脚本生成临场版。"
    )
    lines.append("")
    lines.append("## 方法说明")
    lines.append("")
    lines.append(
        "模型先把双方评分差换算成预期进球，再用 Poisson 分布生成 0-0 到 7-7 的比分矩阵。矩阵中概率最高的比分作为预测比分，所有主胜比分概率相加得到主胜概率，平局比分相加得到平局概率，客胜同理。"
    )
    lines.append("")
    lines.append("这个版本有三个优点：透明、可复现、容易更新。局限是暂未纳入球员伤停、预计首发、赔率和最近友谊赛状态。")
    lines.append("")
    lines.append("## 小组强度概览")
    lines.append("")
    lines.append("| 组别 | 模型头名 | 平均排名 | 球队 |")
    lines.append("|---|---:|---:|---|")
    for item in group_summary:
        lines.append(
            f"| {item['group']} | {item['favorite']} | {item['avg_rank']} | {', '.join(item['teams'])} |"
        )
    lines.append("")
    lines.append("## 最明确的比赛")
    lines.append("")
    lines.append("| 比赛 | 预测比分 | 胜/平/负 | 候选比分 |")
    lines.append("|---|---:|---:|---|")
    for row in confident:
        lines.append(
            f"| {row['date_et']} {row['home']} vs {row['away']} | {row['predicted_score']} | "
            f"{row['home_win_pct']}% / {row['draw_pct']}% / {row['away_win_pct']}% | "
            f"{str(row['top_scores']).replace('|', ', ')} |"
        )
    lines.append("")
    lines.append("## 最开放的比赛")
    lines.append("")
    lines.append("| 比赛 | 预测比分 | 胜/平/负 | 候选比分 |")
    lines.append("|---|---:|---:|---|")
    for row in open_matches:
        lines.append(
            f"| {row['date_et']} {row['home']} vs {row['away']} | {row['predicted_score']} | "
            f"{row['home_win_pct']}% / {row['draw_pct']}% / {row['away_win_pct']}% | "
            f"{str(row['top_scores']).replace('|', ', ')} |"
        )
    lines.append("")
    lines.append("## 72 场逐场预测")
    lines.append("")
    lines.append("| # | 时间 ET | 组 | 比赛 | 预测比分 | xG | 胜/平/负 | 倾向 | 候选比分 |")
    lines.append("|---:|---|---:|---|---:|---:|---:|---|---|")
    for row in predictions:
        lines.append(
            f"| {row['match_no']} | {row['date_et']} {row['time_et']} | {row['group']} | "
            f"{row['home']} vs {row['away']} | {row['predicted_score']} | "
            f"{row['home_xg']:.2f}-{row['away_xg']:.2f} | "
            f"{row['home_win_pct']:.0f}% / {row['draw_pct']:.0f}% / {row['away_win_pct']:.0f}% | "
            f"{confidence_label(row)} | {str(row['top_scores']).replace('|', ', ')} |"
        )
    lines.append("")
    lines.append("## 解读重点")
    lines.append("")
    lines.append(
        "- 巴西 vs 摩洛哥、英格兰 vs 克罗地亚、哥伦比亚 vs 葡萄牙这类强强对话，模型给出的单一最可能比分并不代表高确定性，更多应看胜平负和候选比分。"
    )
    lines.append(
        "- 东道主优势让墨西哥、美国、加拿大的部分比赛胜率上浮，尤其是墨西哥在墨西哥城/瓜达拉哈拉比赛时影响更明显。"
    )
    lines.append(
        "- 小组赛第三轮可能受到轮换和出线形势影响，目前报告按赛前静态强度预测，开赛后应动态修正。"
    )
    lines.append("")
    lines.append("## 后续升级")
    lines.append("")
    lines.append("1. 加入近 20 场国家队比赛，估计进攻、防守、对手强度。")
    lines.append("2. 加入伤病、停赛、预计首发，调整双方 xG。")
    lines.append("3. 加入赔率或市场概率，做校准而不是直接替代模型。")
    lines.append("4. 小组赛开赛后按真实赛果滚动更新第三轮和淘汰赛预测。")
    lines.append("")
    lines.append("## 免责声明")
    lines.append("")
    lines.append("本报告用于数据分析和赛前研究，不构成投注建议。单场比分属于高方差事件，即使模型方向正确，精确比分命中率也天然有限。")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    fixtures = read_csv(FIXTURES_PATH)
    ratings = load_ratings()

    missing = sorted(
        {
            team
            for fixture in fixtures
            for team in [fixture["home"], fixture["away"]]
            if team not in ratings
        }
    )
    if missing:
        raise ValueError(f"Missing ratings for: {', '.join(missing)}")

    predictions = [predict_match(fixture, ratings) for fixture in fixtures]
    fieldnames = [
        "match_no",
        "date_et",
        "time_et",
        "group",
        "home",
        "away",
        "venue",
        "predicted_score",
        "home_xg",
        "away_xg",
        "home_win_pct",
        "draw_pct",
        "away_win_pct",
        "top_scores",
    ]
    write_csv(PREDICTIONS_PATH, predictions, fieldnames)

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(make_report(fixtures, predictions, ratings), encoding="utf-8")
    print(f"Wrote {PREDICTIONS_PATH}")
    print(f"Wrote {REPORT_PATH}")


if __name__ == "__main__":
    main()
