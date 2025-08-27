小米运动数据下载，转成tcv格式

本来想转fit格式的，python的fit-tools库的时间戳有问题
tcv格式易读一点点

sport_record.csv和sport_track_data.csv是从小米隐私里下载的,后缀便便，前面日期删了
1. 一个csv是每条记录的汇总信息
2. 一个csv是每条记录的gpx下载地址




程序大部分是ai写的

1. `sport_track_download.py` 是纯粹对sport_track_data.csv中GPX项做一个下载

2. `mergecsv2tcv.py` 本意是和自动合并两个csv，并且自动下载gpx文件，将summary信息合并到tcv输出。


目前mergecsv2tcv.py产生的文件，还有些问题，上传到igpsport后，没有record产生，直接传gpx是有record的但是没有心率信息