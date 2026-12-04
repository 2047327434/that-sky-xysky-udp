from app import sample_admin_metrics


if __name__ == '__main__':
    if sample_admin_metrics() is None:
        raise SystemExit('官方在线人数不可用，未写入趋势采样')
