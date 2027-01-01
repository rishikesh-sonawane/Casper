import { expect, test } from 'vitest'
import { lightAt } from './light'

test('the light changes at five, eleven, four and eight', () => {
  expect([4, 5, 10, 11, 15, 16, 19, 20, 0].map(lightAt)).toEqual(
    ['night', 'morning', 'morning', 'afternoon', 'afternoon', 'evening', 'evening', 'night', 'night'],
  )
})
