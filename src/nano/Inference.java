package nano;

import java.lang.management.ManagementFactory;
import java.util.Locale;
import java.util.concurrent.*;
import java.util.concurrent.atomic.LongAdder;
import java.util.function.LongConsumer;

// The server owns tickets, slot lifetimes and all counters except CPU/alloc.
// A worker sees only a numeric snapshot, immutable weights and its own scratch.
// A volatile completion publishes the output before a slot can be read or reused.
final class Inference implements AutoCloseable {
    static final int DEFAULT_LIMIT=96, MAX_LIMIT=512, MAX_WORKERS=8, MAX_AGE=2, BATCH=8;
    enum Stale { SCHEDULE, RESET, EXPIRED, COLLISION, GROUND, YAW, DISTANCE, ROUTE, URGENT, RESPONSIVE, COLLECTING, CLOSE }
    static final class Ticket {
        private Slot slot;
        boolean pending(){return slot!=null;}
        void cancel(Stale reason){
            if(slot==null)return;
            // The ticket can be reused before this slot's worker finishes.
            slot.reason=reason;
            slot=null;
        }
    }
    private static final class Slot {
        final Job job=new Job();
        Ticket ticket;
        Stale reason;
        long tick;
        boolean ready,used;
    }
    static final class Job {
        final Planner.Input in=new Planner.Input();
        Model model;
        int index;
        float risk;
        long ns;
        boolean failed;
        volatile boolean done;
    }
    static final class Meter {
        private static final java.lang.management.ThreadMXBean bean=ManagementFactory.getThreadMXBean();
        private static final com.sun.management.ThreadMXBean allocation=
            bean instanceof com.sun.management.ThreadMXBean ext && ext.isThreadAllocatedMemorySupported() && ext.isThreadAllocatedMemoryEnabled()?ext:null;
        final LongAdder cpu=new LongAdder(),bytes=new LongAdder();
        static long cpuNow(){
            return bean.isCurrentThreadCpuTimeSupported() && bean.isThreadCpuTimeEnabled()
                ?bean.getCurrentThreadCpuTime():-1;
        }
        static long allocated(){return allocation==null?-1:allocation.getCurrentThreadAllocatedBytes();}
    }
    // One runnable per group instead of a Future and a callback for each NPC.
    private static final class Batch implements Runnable {
        private static final ThreadLocal<Planner> local=ThreadLocal.withInitial(Planner::new);
        final Job[] jobs=new Job[BATCH];
        final Meter meter;
        int size;
        Batch(Meter meter){this.meter=meter;}
        public void run(){
            long cpu=Meter.cpuNow(),bytes=Meter.allocated();
            Planner planner=local.get();
            for(int i=0;i<size;i++){
                if(Thread.currentThread().isInterrupted())break; // retired pool
                Job j=jobs[i];
                long start=System.nanoTime();
                try{
                    j.index=planner.choose(j.model,j.in);
                    j.risk=planner.risk;
                }catch(RuntimeException e){
                    j.failed=true;
                }finally{
                    j.ns=System.nanoTime()-start;
                    j.done=true; // last worker access to this job
                }
            }
            if(cpu>=0)meter.cpu.add(Math.max(0,Meter.cpuNow()-cpu));
            if(bytes>=0)meter.bytes.add(Math.max(0,Meter.allocated()-bytes));
        }
    }

    private final LongConsumer timing;
    private final Meter meter=new Meter();
    private final Slot[] slots=new Slot[MAX_LIMIT];
    private final long[] staleByReason=new long[Stale.values().length];
    private ThreadPoolExecutor pool;
    private Batch building;
    private long tick;
    private int active;
    int workers,limit;
    long submitted,completed,applied,stale,rejected,failures,batches;
    Inference(LongConsumer timing){this.timing=timing;}

    void configure(int count,int cap){
        if(count<0 || count>MAX_WORKERS || cap<1 || cap>MAX_LIMIT)
            throw new IllegalArgumentException("invalid worker count or limit");
        if(count==workers && cap==limit)return;
        close();
        workers=count;
        limit=cap;
        if(count==0)return;
        var factory=Thread.ofPlatform().daemon(true).inheritInheritableThreadLocals(false)
            .name("jepa-infer-",1).factory();
        pool=new ThreadPoolExecutor(count,count,0,TimeUnit.MILLISECONDS,
            new ArrayBlockingQueue<>(cap),factory,new ThreadPoolExecutor.AbortPolicy());
        pool.prestartAllCoreThreads();
        for(int i=0;i<cap;i++)slots[i]=new Slot();
    }
    private long inlinePath,inlineObstacle;
    // A native path can redirect movement in the same AI step. A nearby
    // obstacle can invalidate the reflex before a queued result is usable.
    // Keep the full planner on these decisions, without touching the queue.
    boolean canDeferMovement(boolean nativePath,boolean obstacle){
        if(nativePath){inlinePath++;return false;}
        if(obstacle){inlineObstacle++;return false;}
        return true;
    }
    boolean submit(Ticket ticket,Model model,Planner.Input source){
        if(pool==null || active>=limit){rejected++;return false;}
        if(ticket.pending())throw new IllegalStateException("duplicate inference");
        Slot s=slots[active++];
        ticket.slot=s;s.ticket=ticket;s.tick=tick;s.ready=s.used=false;s.reason=null;
        Job j=s.job;
        j.model=model;j.done=j.failed=false;
        j.in.copyFrom(source);
        if(building==null)building=new Batch(meter);
        building.jobs[building.size++]=j;
        submitted++;
        if(building.size==BATCH)flush();
        return true;
    }
    private void flush(){
        Batch batch=building;
        if(batch==null)return;
        building=null;
        // At most limit outstanding jobs, hence at most limit queued batches.
        pool.execute(batch);
        batches++;
    }
    // Poll only at tick boundaries. Never wait for an individual worker.
    void begin(){
        tick++;
        for(int i=active-1;i>=0;i--){
            Slot s=slots[i];
            Job j=s.job;
            if(tick-s.tick>MAX_AGE && s.ticket.slot==s)s.ticket.cancel(Stale.EXPIRED);
            if(!j.done)continue;
            if(!s.ready){
                s.ready=true;
                if(j.failed)failures++;
                else{completed++;timing.accept(j.ns);}
            }
            if(j.failed || s.ticket.slot!=s)release(i);
        }
    }
    // Returned fields are borrowed by the server only until end() of this tick.
    Job take(Ticket ticket){
        Slot s=ticket.slot;
        if(s==null || !s.ready)return null;
        ticket.slot=null;
        s.used=true;
        applied++;
        return s.job;
    }
    void end(){
        flush();
        for(int i=active-1;i>=0;i--){
            Slot s=slots[i];
            if(s.ready && s.ticket.slot!=s)release(i);
        }
    }
    private void recordStale(Stale reason){
        staleByReason[reason.ordinal()]++;
        stale++;
    }
    private void release(int i){
        Slot s=slots[i];
        if(s.ticket.slot==s)s.ticket.slot=null;
        if(!s.used && !s.job.failed)recordStale(s.reason);
        s.ticket=null;
        s.job.model=null;
        slots[i]=slots[--active];
        slots[active]=s;
    }
    int inflight(){return active;}
    public void close(){
        if(pool!=null)pool.shutdownNow();
        // Never recycle storage retired with a worker that may still be running.
        for(int i=0;i<active;i++){
            Slot s=slots[i];
            if(s.ticket.slot==s)s.ticket.cancel(Stale.CLOSE);
            if(!s.used)recordStale(s.reason);
        }
        java.util.Arrays.fill(slots,null);
        pool=null;building=null;workers=limit=active=0;
    }
    String stats(){
        Runtime rt=Runtime.getRuntime();
        String stats=String.format(Locale.ROOT,
            "workers=%d limit=%d inflight=%d submitted=%d completed=%d applied=%d stale=%d rejected=%d failures=%d batches=%d worker_cpu_ms=%.3f worker_alloc_mb=%.3f heap_mb=%.1f heap_max_mb=%.1f",
            workers,limit,active,submitted,completed,applied,stale,rejected,failures,batches,
            Meter.cpuNow()<0?-1.:meter.cpu.sum()/1e6,Meter.allocation==null?-1.:meter.bytes.sum()/1048576.,
            (rt.totalMemory()-rt.freeMemory())/1048576.,rt.maxMemory()/1048576.);
        StringBuilder result=new StringBuilder(stats);
        for(Stale reason:Stale.values())
            result.append(" stale_").append(reason.name().toLowerCase(Locale.ROOT)).append('=')
                .append(staleByReason[reason.ordinal()]);
        return result.append(" inline_path=").append(inlinePath)
            .append(" inline_obstacle=").append(inlineObstacle).toString();
    }
}
