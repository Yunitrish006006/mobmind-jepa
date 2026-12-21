package nano;

import java.io.*;
import java.nio.file.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicLong;

// Big-endian, one file per capture session. Never retain a player identifier.
final class Experience implements AutoCloseable {
    private static final int ROW = 1 + 8 + 272*4;
    private final ArrayBlockingQueue<byte[]> queue=new ArrayBlockingQueue<>(1024);
    private final ArrayBlockingQueue<byte[]> free=new ArrayBlockingQueue<>(1024);
    private final byte[] end=new byte[0];
    private final Thread writer;
    private volatile IOException error;
    final AtomicLong written=new AtomicLong();
    long dropped;
    Experience(Path dir) throws IOException {
        Files.createDirectories(dir);
        var file=dir.resolve(System.currentTimeMillis()+".jep");
        var out=new DataOutputStream(new BufferedOutputStream(Files.newOutputStream(file,StandardOpenOption.CREATE_NEW)));
        out.writeInt(0x4a455032);
        for(int i=0;i<1024;i++) free.add(new byte[ROW]);
        writer=Thread.ofPlatform().name("jepa-capture").daemon().start(()-> {
            try(out) {
                while(true) {
                    var row=queue.poll(1,TimeUnit.SECONDS);
                    if(row==end) break;
                    if(row==null){out.flush();continue;}
                    out.write(row);
                    free.add(row);
                    long n=written.incrementAndGet();
                    if(n%256==0) out.flush();
                    if(n%10000==0) System.out.println("[JEPA] recorded "+n);
                }
            } catch(Exception e) {
                error=new IOException(e);
                System.err.println("[JEPA] capture stopped: "+e);
            }
        });
    }
    void push(int source,long seed,float[] obs,float[] act,float[] next) {
        if(error!=null){dropped++;return;}
        var bytes=free.poll();
        if(bytes==null){dropped++;return;}
        var buf=java.nio.ByteBuffer.wrap(bytes);
        buf.put((byte)source).putLong(seed);
        for(float f:obs)buf.putFloat(f);
        for(float f:act)buf.putFloat(f);
        for(float f:next)buf.putFloat(f);
        queue.add(bytes);
    }
    public void close() throws IOException {
        try {
            while(writer.isAlive() && !queue.offer(end,100,TimeUnit.MILLISECONDS)) {}
            writer.join();
        } catch(InterruptedException e){Thread.currentThread().interrupt();throw new IOException(e);}
        if(error!=null) throw error;
    }
}
