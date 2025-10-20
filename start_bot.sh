#!/bin/bash

# Twitter to Telegram Bot 启动脚本

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# 脚本目录
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

# PID文件
PID_FILE="bot.pid"

# 日志文件
LOG_FILE="bot.log"

# 检查Python和虚拟环境
check_python() {
    # 优先使用虚拟环境
    if [ -f "$SCRIPT_DIR/venv/bin/python" ]; then
        PYTHON_CMD="$SCRIPT_DIR/venv/bin/python"
        PIP_CMD="$SCRIPT_DIR/venv/bin/pip"
        echo -e "${GREEN}使用虚拟环境 Python${NC}"
    elif [ -f "$SCRIPT_DIR/venv/bin/python3" ]; then
        PYTHON_CMD="$SCRIPT_DIR/venv/bin/python3"
        PIP_CMD="$SCRIPT_DIR/venv/bin/pip3"
        echo -e "${GREEN}使用虚拟环境 Python3${NC}"
    elif command -v python3 &> /dev/null; then
        PYTHON_CMD="python3"
        PIP_CMD="pip3"
        echo -e "${YELLOW}警告: 未找到虚拟环境，使用系统 Python3${NC}"
    elif command -v python &> /dev/null; then
        PYTHON_CMD="python"
        PIP_CMD="pip"
        echo -e "${YELLOW}警告: 未找到虚拟环境，使用系统 Python${NC}"
    else
        echo -e "${RED}错误: 未找到Python${NC}"
        exit 1
    fi
    echo -e "${GREEN}Python路径: $PYTHON_CMD${NC}"
    echo -e "${GREEN}Python版本: $($PYTHON_CMD --version)${NC}"
}

# 检查依赖
check_dependencies() {
    echo -e "${YELLOW}检查依赖...${NC}"
    
    # 检查主要依赖
    $PYTHON_CMD -c "import telegram" 2>/dev/null
    if [ $? -ne 0 ]; then
        echo -e "${RED}缺少 python-telegram-bot，正在安装...${NC}"
        $PIP_CMD install python-telegram-bot
    fi
    
    $PYTHON_CMD -c "import aiohttp" 2>/dev/null
    if [ $? -ne 0 ]; then
        echo -e "${RED}缺少 aiohttp，正在安装...${NC}"
        $PIP_CMD install aiohttp
    fi
    
    $PYTHON_CMD -c "import DrissionPage" 2>/dev/null
    if [ $? -ne 0 ]; then
        echo -e "${RED}缺少 DrissionPage，正在安装...${NC}"
        $PIP_CMD install 'DrissionPage>=4.1.1.2'
    fi
    
    echo -e "${GREEN}依赖检查完成${NC}"
}

# 停止旧进程
stop_old_process() {
    if [ -f "$PID_FILE" ]; then
        OLD_PID=$(cat "$PID_FILE")
        if ps -p "$OLD_PID" > /dev/null 2>&1; then
            echo -e "${YELLOW}停止旧进程 (PID: $OLD_PID)...${NC}"
            kill -TERM "$OLD_PID"
            sleep 2
            
            # 如果进程还在运行，强制终止
            if ps -p "$OLD_PID" > /dev/null 2>&1; then
                echo -e "${YELLOW}强制终止进程...${NC}"
                kill -KILL "$OLD_PID"
            fi
        fi
        rm -f "$PID_FILE"
    fi
}

# 清理Chrome调试实例
cleanup_chrome() {
    echo -e "${YELLOW}清理Chrome调试实例...${NC}"
    # 查找并关闭所有Chrome调试实例
    ps aux | grep -E "Chrome.*remote-debugging-port" | grep -v grep | awk '{print $2}' | while read pid; do
        if [ ! -z "$pid" ]; then
            echo -e "${YELLOW}关闭Chrome进程: $pid${NC}"
            kill -9 "$pid" 2>/dev/null
        fi
    done
}

# 启动机器人
start_bot() {
    echo -e "${GREEN}启动 Twitter to Telegram Bot...${NC}"
    
    # 设置代理（如果需要）
    if [ ! -z "$HTTP_PROXY" ]; then
        echo -e "${YELLOW}使用代理: $HTTP_PROXY${NC}"
    fi
    
    # 后台启动机器人
    nohup $PYTHON_CMD bot_main.py > "$LOG_FILE" 2>&1 &
    BOT_PID=$!
    
    # 保存PID
    echo $BOT_PID > "$PID_FILE"
    
    # 等待几秒检查是否成功启动
    sleep 3
    
    if ps -p "$BOT_PID" > /dev/null 2>&1; then
        echo -e "${GREEN}✅ 机器人启动成功 (PID: $BOT_PID)${NC}"
        echo -e "${GREEN}日志文件: $LOG_FILE${NC}"
        echo -e "${GREEN}使用 'tail -f $LOG_FILE' 查看日志${NC}"
    else
        echo -e "${RED}❌ 机器人启动失败${NC}"
        echo -e "${RED}查看日志: tail -n 50 $LOG_FILE${NC}"
        exit 1
    fi
}

# 显示状态
show_status() {
    if [ -f "$PID_FILE" ]; then
        PID=$(cat "$PID_FILE")
        if ps -p "$PID" > /dev/null 2>&1; then
            echo -e "${GREEN}机器人运行中 (PID: $PID)${NC}"
            
            # 显示内存使用
            if command -v ps &> /dev/null; then
                MEM_INFO=$(ps -o pid,vsz,rss,comm -p "$PID" | tail -1)
                echo -e "${GREEN}内存使用: $MEM_INFO${NC}"
            fi
        else
            echo -e "${RED}机器人未运行（PID文件存在但进程已停止）${NC}"
        fi
    else
        echo -e "${YELLOW}机器人未运行${NC}"
    fi
}

# 主函数
main() {
    case "${1:-start}" in
        start)
            check_python
            check_dependencies
            stop_old_process
            cleanup_chrome
            start_bot
            ;;
        stop)
            stop_old_process
            cleanup_chrome
            echo -e "${GREEN}机器人已停止${NC}"
            ;;
        restart)
            stop_old_process
            cleanup_chrome
            sleep 2
            check_python
            check_dependencies
            start_bot
            ;;
        status)
            show_status
            ;;
        logs)
            if [ -f "$LOG_FILE" ]; then
                tail -f "$LOG_FILE"
            else
                echo -e "${RED}日志文件不存在${NC}"
            fi
            ;;
        *)
            echo "用法: $0 {start|stop|restart|status|logs}"
            echo "  start   - 启动机器人"
            echo "  stop    - 停止机器人"
            echo "  restart - 重启机器人"
            echo "  status  - 查看状态"
            echo "  logs    - 查看日志"
            exit 1
            ;;
    esac
}

# 运行主函数
main "$@"