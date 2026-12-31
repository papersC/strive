const net=require("net");const d=+process.argv[2];
for(let i=1;i<5;i++)for(let j=1;j<5;j++)if(i!==j)net.createServer(c=>{const u=net.connect(30302+j,"127.0.0.1");c.setNoDelay();u.setNoDelay();const p=(a,b)=>{a.on("data",x=>d?setTimeout(()=>b.writable&&b.write(x),d):b.write(x));a.on("close",()=>setTimeout(()=>b.destroy(),d));a.on("error",()=>{});};p(c,u);p(u,c);}).listen(31000+i*10+j,"127.0.0.1");
