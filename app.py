import streamlit as st
import pandas as pd
from nba_api.stats.static import teams
from nba_api.stats.endpoints import teamplayeronoffdetails
import datetime # 🔥 현재 날짜와 시간을 불러오기 위한 모듈 추가

# 1. 페이지 기본 설정
st.set_page_config(page_title="NBA 범인 찾기 프로젝트", layout="wide")
st.title("🏀 NBA 온/오프 코트 마진 분석기")
st.write("선택한 팀의 핵심 로스터를 대상으로 온/오프 득실 마진(Net Rating) 차이를 분석합니다.")

# 2. 팀 목록 불러오기 (알파벳 순 정렬 및 캐싱)
@st.cache_data
def load_teams():
    nba_teams = teams.get_teams()
    nba_teams_sorted = sorted(nba_teams, key=lambda x: x['full_name'])
    return {team['full_name']: team['id'] for team in nba_teams_sorted}

team_dict = load_teams()
team_names = list(team_dict.keys())

# 🔥 (3) 편의를 위해 Boston Celtics를 첫 화면 기본값으로 설정
try:
    default_index = team_names.index("Boston Celtics")
except ValueError:
    default_index = 0

selected_team = st.selectbox("🔍 분석할 팀을 선택하세요:", team_names, index=default_index)
team_id = team_dict[selected_team]

# 🔥 (1) 현재 날짜 기반으로 '최근 5년 시즌 목록'을 영구적으로 자동 생성하는 함수
def get_dynamic_seasons(num_seasons=5):
    now = datetime.datetime.now()
    current_year = now.year
    
    # NBA 정규 시즌은 보통 10월에 시작하므로, 10월 이전이면 작년도 시작 시즌이 최신임
    if now.month < 10:
        start_year = current_year - 1
    else:
        start_year = current_year
        
    seasons = []
    for i in range(num_seasons):
        y1 = start_year - i
        y2 = str(y1 + 1)[-2:] # 연도의 마지막 두 자리만 추출 (예: 2027 -> 27)
        seasons.append(f"{y1}-{y2}")
    return seasons

# 3. 사이드바: 자동화된 시즌 선택 및 통계 필터
st.sidebar.header("⚙️ 분석 조건 설정")

# 동적 생성 함수를 호출하여 드롭다운 리스트에 반영
season_list = get_dynamic_seasons(5) 
selected_season = st.sidebar.selectbox("📅 분석할 시즌 선택:", season_list)

st.sidebar.write("---")
st.sidebar.write("스몰 샘플 사이즈 왜곡 방지 기준")
# 🔥 (2) 출장 경기 수 기본값을 30경기에서 15경기로 변경
min_gp = st.sidebar.number_input("최소 출장 경기 수", min_value=1, max_value=82, value=15)
min_mpg = st.sidebar.number_input("최소 경기당 출전 시간(분)", min_value=1, max_value=48, value=20)

# 4. 데이터 추출 및 분석 로직
if st.button("데이터 추출하기"):
    with st.spinner("NBA 공식 서버에서 데이터를 분석 중입니다... (약 5~10초 소요)"):
        try:
            # API 호출
            on_off_data = teamplayeronoffdetails.TeamPlayerOnOffDetails(
                team_id=team_id, 
                season=selected_season, 
                measure_type_detailed_defense='Advanced'
            )
            
            on_court_df = on_off_data.get_data_frames()[1]
            off_court_df = on_off_data.get_data_frames()[2]
            
            # 필요한 컬럼 추출
            on_sub = on_court_df[['VS_PLAYER_ID', 'VS_PLAYER_NAME', 'MIN', 'GP', 'NET_RATING']].rename(
                columns={'VS_PLAYER_ID': 'PLAYER_ID', 'VS_PLAYER_NAME': 'PLAYER_NAME', 'NET_RATING': 'ON_NET_RATING'}
            )
            off_sub = off_court_df[['VS_PLAYER_ID', 'NET_RATING']].rename(
                columns={'VS_PLAYER_ID': 'PLAYER_ID', 'NET_RATING': 'OFF_NET_RATING'}
            )
            
            # 병합 및 파생 변수 계산
            df = pd.merge(on_sub, off_sub, on='PLAYER_ID')
            df['MIN_PER_GAME'] = df['MIN'] / df['GP']
            
            # 5. 신뢰도 필터 적용
            condition = (df['MIN_PER_GAME'] >= min_mpg) & (df['GP'] >= min_gp)
            df_filtered = df[condition].copy()
            
            if not df_filtered.empty:
                # 넷 스윙 계산
                df_filtered['NET_SWING'] = df_filtered['ON_NET_RATING'] - df_filtered['OFF_NET_RATING']
                df_filtered = df_filtered.round(1)
                
                # 6. 범인 색출
                culprit = df_filtered.loc[df_filtered['NET_SWING'].idxmin()]
                
                # 결과 출력
                st.divider()
                st.header(f"🚨 {selected_season} 시즌 1등 범인 (Worst Net Swing)")
                
                col1, col2 = st.columns([1, 3])
                
                with col1:
                    image_url = f"https://cdn.nba.com/headshots/nba/latest/1040x760/{culprit['PLAYER_ID']}.png"
                    st.image(image_url, caption=culprit['PLAYER_NAME'], width=220)
                    
                with col2:
                    st.subheader(f"⚠️ {culprit['PLAYER_NAME']}")
                    st.write("이 선수가 코트에 있을 때 팀의 전력이 가장 심각하게 훼손됩니다.")
                    st.metric(label="온/오프 코트 마진 합 (Net Swing)", value=f"{culprit['NET_SWING']} 점")
                    st.write(f"▶ **출전 시** 팀 마진: **{culprit['ON_NET_RATING']}** 점")
                    st.write(f"▶ **결장 시** 팀 마진: **{culprit['OFF_NET_RATING']}** 점")
                    st.write(f"▶ **시즌 기록**: {culprit['GP']}경기 출장, 평균 {culprit['MIN_PER_GAME']:.1f}분 소화")
                    
                st.divider()
                
                # 7. 표 출력
                st.subheader("📋 핵심 로스터 On/Off 마진 데이터")
                df_sorted = df_filtered.sort_values(by="NET_SWING", ascending=False).reset_index(drop=True)
                
                df_display = df_sorted[['PLAYER_NAME', 'GP', 'MIN_PER_GAME', 'ON_NET_RATING', 'OFF_NET_RATING', 'NET_SWING']]
                df_display.columns = ['선수명', '출장 경기수', '경기당 출전(분)', '온 코트 넷 레이팅', '오프 코트 넷 레이팅', '넷 스윙(차이)']
                
                st.dataframe(df_display, use_container_width=True)
                
            else:
                st.warning(f"선택한 조건(평균 {min_mpg}분 & {min_gp}경기 이상 출장)을 만족하는 선수가 없습니다.")
                
        except Exception as e:
            st.error("데이터 처리 중 오류가 발생했습니다. 잠시 후 다시 시도해 주십시오.")
            st.write(f"상세 오류 내역: {e}")