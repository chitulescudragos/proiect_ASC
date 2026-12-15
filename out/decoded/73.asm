.globl main
.data
L0:
    .long 180
L1:
    .asciz "%u\n"
.text
main:
    pushl %ebx
    movl $1, %eax
    cpuid
    movl L0, %eax
    testl $8388608, %ecx
    je L2
    popcntl %eax, %edx
    jmp L4
L2:
    xorl %edx, %edx
    movl $32, %ecx
L3:
    shrl $1, %eax
    adcl $0, %edx
    loop L3
L4:
    pushl %edx
    pushl $L1
    call printf
    addl $8, %esp
    popl %ebx
    xorl %eax, %eax
    ret
