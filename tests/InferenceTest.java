package nano;

import java.nio.file.Path;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Locale;
import java.util.Random;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import nano.Inference.Stale;

public final class InferenceTest {
    // Keep fake ticks deterministic even when the machine is busy. Only this
    // test harness gates workers or waits for them, never the inference API.
    private static ThreadPoolExecutor executor(Inference pool) throws ReflectiveOperationException {
        var field=Inference.class.getDeclaredField("pool");
        field.setAccessible(true);
        return (ThreadPoolExecutor)field.get(pool);
    }
    private static void awaitTasks(ThreadPoolExecutor executor,long target) throws InterruptedException {
        long start=System.nanoTime();
        while(executor.getCompletedTaskCount()<target){
            if(System.nanoTime()-start>TimeUnit.SECONDS.toNanos(10))
                throw new AssertionError("worker did not finish");
            Thread.sleep(1);
        }
    }
    private static final class Gate implements AutoCloseable {
        final CountDownLatch entered=new CountDownLatch(1),release=new CountDownLatch(1);
        volatile boolean timedOut;
        Gate(ThreadPoolExecutor executor) throws InterruptedException {
            executor.execute(()->{
                entered.countDown();
                try{timedOut=!release.await(10,TimeUnit.SECONDS);}
                catch(InterruptedException shutdown){Thread.currentThread().interrupt();}
            });
            if(!entered.await(10,TimeUnit.SECONDS))throw new AssertionError("worker did not start");
        }
        public void close(){release.countDown();assert !timedOut : "tick blocked on a worker";}
    }
    private static Planner.Input sample(int id){
        Random rng=new Random(id+61026);
        Planner.Input in=new Planner.Input();
        in.count=5;in.depth=id%5+1;in.reflex=(id+2)%5;
        in.yaw=id;in.curiosity=rng.nextFloat();in.aversion=2+4*rng.nextDouble();
        for(int i=0;i<in.obs.length;i++)in.obs[i]=rng.nextFloat();
        for(int i=0;i<in.count;i++){
            // Alternate strong, conflicting preferences with close decisions.
            in.bases[i]=id%2==0 && i==id%5?20:rng.nextDouble()*.05;
            for(int k=0;k<16;k++)in.actions[i][k]=2*rng.nextFloat()-1;
        }
        return in;
    }
    private static void verify(Inference p,Inference.Ticket ticket,Model model,int id){
        Planner.Input expected=sample(id);
        Planner reference=new Planner();
        int winner=reference.choose(model,expected);
        Inference.Job job=p.take(ticket);
        assert job!=null && job.model==model && job.in.yaw==id : id;
        assert job.index==winner && Float.floatToRawIntBits(job.risk)==Float.floatToRawIntBits(reference.risk);
        assert Arrays.equals(job.in.obs,expected.obs) && Arrays.deepEquals(job.in.actions,expected.actions);
        assert !ticket.pending() && p.take(ticket)==null;
    }
    private static void reasons(Inference p,String... expected){
        String stats=p.stats();
        var counts=new HashMap<String,Long>();
        long sum=0;
        for(String field:stats.split(" "))if(field.startsWith("stale_")){
            int equals=field.indexOf('=');
            long value=Long.parseLong(field.substring(equals+1));
            assert counts.put(field.substring(6,equals),value)==null : stats;
            sum+=value;
        }
        assert sum==p.stale && sum==expected.length && counts.size()==Stale.values().length : stats;
        for(Stale reason:Stale.values()){
            String name=reason.name().toLowerCase(Locale.ROOT);
            assert counts.get(name)==Arrays.stream(expected).filter(name::equals).count() : stats;
        }
    }
    private static void batches(Model model,int workers) throws Exception {
        Thread server=Thread.currentThread();
        int[] timings={0};
        int cap=5*Inference.BATCH+3;
        Inference.Ticket[] tickets=new Inference.Ticket[cap];
        Arrays.setAll(tickets,i->new Inference.Ticket());
        Planner.Input reused=new Planner.Input();
        try(Inference p=new Inference(ns->{assert Thread.currentThread()==server && ns>=0;timings[0]++;})){
            p.configure(workers,cap);
            ThreadPoolExecutor e=executor(p);
            for(int round=0;round<6;round++){
                p.begin();
                for(int i=0;i<cap;i++){
                    reused.copyFrom(sample(round*cap+i));
                    assert p.submit(tickets[i],model,reused);
                    assert tickets[i].pending() && p.take(tickets[i])==null;
                }
                reused.copyFrom(sample(9999));
                Inference.Ticket extra=new Inference.Ticket();
                assert !p.submit(extra,model,reused) && !extra.pending() && p.inflight()==cap;
                p.end();
                assert p.batches==(round+1L)*6;
                awaitTasks(e,p.batches);
                // Worker completion alone never makes a mid-tick result visible.
                assert p.take(tickets[0])==null;
                p.begin();
                for(int i=cap-1;i>=0;i--)verify(p,tickets[i],model,round*cap+i);
                p.end();
                assert p.inflight()==0 && p.submitted==(round+1L)*cap;
                assert p.applied==p.submitted && p.completed==p.applied && timings[0]==p.completed;
                assert p.stale==0 && p.rejected==round+1 && p.failures==0 : p.stats();
                reasons(p);
            }
        }
    }
    private static void stale(Model model) throws Exception {
        Inference.Ticket t=new Inference.Ticket();
        try(Inference p=new Inference(ns->{})){
            p.configure(1,2);
            ThreadPoolExecutor e=executor(p);
            try(Gate gate=new Gate(e)){
                p.begin();
                assert p.submit(t,model,sample(1));
                t.cancel(Stale.SCHEDULE);
                t.cancel(Stale.RESET); // already detached, keep the first cause
                assert p.submit(t,model,sample(2));
                p.end();
                p.begin();
                assert p.take(t)==null && t.pending() && p.completed==0;
                reasons(p); // cancellation is not counted until release
                p.end();
            }
            awaitTasks(e,2); // gate and batch
            p.begin();
            verify(p,t,model,2); // the ticket now belongs to the newer job
            p.end();
            assert p.completed==2 && p.applied==1 && p.stale==1 && p.inflight()==0;
            reasons(p,"schedule");

            try(Gate gate=new Gate(e)){
                p.begin();
                assert p.submit(t,model,sample(3));
                p.end();
                for(int i=0;i<Inference.MAX_AGE;i++){
                    p.begin();
                    assert t.pending() && p.take(t)==null;
                    p.end();
                }
                p.begin();
                assert !t.pending() && p.inflight()==1; // old slot still owned by worker
                reasons(p,"schedule");
                assert p.submit(t,model,sample(4));
                assert !p.submit(new Inference.Ticket(),model,sample(5));
                p.end();
            }
            awaitTasks(e,5);
            p.begin();
            verify(p,t,model,4);
            p.end();
            assert p.completed==4 && p.applied==2 && p.stale==2 && p.inflight()==0;
            reasons(p,"schedule","expired");

            // Even completed results must expire if an actor stops ticking.
            p.begin();
            assert p.submit(t,model,sample(6));
            p.end();
            awaitTasks(e,6);
            for(int i=0;i<Inference.MAX_AGE;i++){
                p.begin();
                assert t.pending() && p.completed==5;
                p.end();
            }
            p.begin();
            assert !t.pending() && p.take(t)==null && p.stale==3 && p.inflight()==0;
            p.end();
            reasons(p,"schedule","expired","expired");

            p.begin();
            assert p.submit(t,model,sample(7));
            p.end();
            awaitTasks(e,7);
            p.begin();
            t.cancel(Stale.COLLISION); // ready but not taken
            p.end();
            assert p.completed==6 && p.applied==2 && p.inflight()==0;
            reasons(p,"schedule","expired","expired","collision");
        }
    }
    private static void reconfigure(Model model) throws Exception {
        Inference.Ticket t=new Inference.Ticket(),u=new Inference.Ticket();
        ThreadPoolExecutor last;
        Inference p=new Inference(ns->{});
        try(p){
            p.configure(0,2);
            assert !p.submit(t,model,sample(1)) && !t.pending();
            p.configure(1,2);
            ThreadPoolExecutor old=executor(p);
            try(Gate gate=new Gate(old)){
                p.begin();
                assert p.submit(t,model,sample(2));
                p.end();
                p.begin();
                assert p.submit(u,model,sample(3));
                p.configure(2,3); // one queued, one not yet flushed
                assert old.isShutdown() && !t.pending() && !u.pending();
                assert p.stale==2 && p.inflight()==0;
                reasons(p,"close","close");
                assert p.submit(t,model,sample(4));
                p.end();
            }
            assert old.awaitTermination(10,TimeUnit.SECONDS);
            last=executor(p);
            awaitTasks(last,1);
            p.begin();
            verify(p,t,model,4);
            p.end();
            assert p.submitted==3 && p.completed==1 && p.applied==1 && p.failures==0;
            p.begin();
            assert p.submit(t,model,sample(5));
            assert p.submit(u,model,sample(6));
            p.end();
            awaitTasks(last,2);
            p.begin();
            verify(p,t,model,5); // close before end() must not count a taken slot
            u.cancel(Stale.RESET); // retain the original reason across shutdown
            assert p.submit(u,model,sample(7)); // same ticket, different slot
        }
        assert !t.pending() && !u.pending() && last.awaitTermination(10,TimeUnit.SECONDS);
        assert p.completed==3 && p.applied==2 && p.failures==0;
        reasons(p,"close","close","reset","close");
    }
    private static void movement() {
        try(Inference p=new Inference(ns->{throw new AssertionError("unexpected inference");})){
            assert p.canDeferMovement(false,false);
            assert !p.canDeferMovement(true,false);
            assert !p.canDeferMovement(false,true);
            assert !p.canDeferMovement(true,true);
            assert p.stats().contains(" inline_path=2 inline_obstacle=1") : p.stats();
            assert p.inflight()==0 && p.submitted==0 && p.stale==0 && p.rejected==0;
        }
    }
    public static void main(String[] args) throws Exception {
        if(!InferenceTest.class.desiredAssertionStatus())throw new AssertionError("enable -ea");
        Model model=new Model(Path.of(args[0]));
        movement();
        batches(model,1);
        batches(model,4);
        stale(model);
        reconfigure(model);
        System.out.println("Async isolation, batches, cap, cancellation, expiry, restart and shutdown OK");
    }
}
