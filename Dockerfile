FROM mcr.microsoft.com/dotnet/sdk:8.0-bookworm-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends git python3 ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /kit
COPY iraqi-topics.patch dead-mute.patch prepare_linux.py DbInit.cs DbInit.csproj verify.py variant-events.txt ./
RUN git init /src && git -C /src remote add origin https://github.com/GreyWolfDev/Werewolf.git && git -C /src fetch --depth=1 origin fb42de262e52388e5e34887e936eabff0450247d && git -C /src checkout --detach FETCH_HEAD && git -C /src apply --check /kit/iraqi-topics.patch && git -C /src apply /kit/iraqi-topics.patch
RUN git -C /src apply --check /kit/dead-mute.patch && git -C /src apply /kit/dead-mute.patch
RUN python3 /kit/prepare_linux.py /src
RUN dotnet build "/src/Werewolf for Telegram/Werewolf Control/Railway.csproj" -c Release -m:1 -o /out/control
RUN dotnet build "/src/Werewolf for Telegram/Werewolf Node/Railway.csproj" -c Release -m:1 -o /out/node
RUN dotnet build /kit/DbInit.csproj -c Release -m:1 -o /out/dbinit
FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends mono-complete ca-certificates libgdiplus bash && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=build /out/control /app/control
COPY --from=build /out/node /app/node
COPY --from=build /out/dbinit /app/dbinit
COPY --from=build ["/src/Werewolf for Telegram/Languages", "/app/Languages"]
COPY --from=build /src/railway-schema.sql /app/railway-schema.sql
COPY register_iraqi.sql start.sh /app/
RUN mkdir -p /app/Logs /app/TempLanguageFiles && chmod 755 /app/start.sh
ENTRYPOINT ["/app/start.sh"]
